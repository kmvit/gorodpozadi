"""Publish an editor-approved archive from stdin, retaining existing Wagtail URLs."""
import hashlib
import io
import json
import sys
from zipfile import ZipFile

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.text import slugify
from wagtail.documents import get_document_model
from wagtail.images import get_image_model
from wagtail.models import Page, Site

from home.models import Article, Journal
from seo.models import SEOSettings


def asset(model, content, title, name):
    """Reuse the exact file when a transaction is retried."""
    field = model._meta.get_field("file")
    instance = model(title=title)
    path = field.generate_filename(instance, name)
    existing = model.objects.filter(file=path).first()
    if existing or field.storage.exists(path):
        with field.storage.open(path, "rb") as stream:
            if stream.read() != content:
                raise CommandError(f"Different content at {path}")
        if existing:
            return existing
        instance.file = path
    else:
        instance.file = ContentFile(content, name=name)
    instance.save()
    return instance


def prepare_page(journal, slug, item):
    current = Page.objects.child_of(journal).filter(slug=slug).first()
    if current is None:
        if item["base"] is not None:
            raise CommandError(f"Missing article: {slug}")
        return Article(title=item["title"], slug=slug, section=item["section"],
                       cover_id=item["cover"], in_feed=False, live=False)
    page = Article.objects.select_for_update().get(pk=current.pk)
    if (page.latest_revision_id != item["base"] or not page.live
            or page.has_unpublished_changes or page.locked or page.current_workflow_state
            or page.go_live_at or page.expire_at or page.cover_id != item["cover"]):
        raise CommandError(f"Review changes or scheduling before replacing {slug}")
    return page


def bind_files(page, item, archive):
    slug = page.slug
    photo = asset(get_image_model(), archive.read(f"{slug}.webp"),
                  item["image_title"], f"gp-{slug}.webp")
    doc = asset(get_document_model(), archive.read(f"{slug}.xlsx"),
                item["document_title"], f"gp-{slug}.xlsx")
    marker = f'linktype="document" id="{item["document"]}"'
    images = links = 0
    for block in item["content"]:
        value = block["value"]
        if block["type"] == "illustration" and value["image"] == item["image"]:
            value["image"] = photo.pk
            images += 1
        if block["type"] == "text" and marker in value:
            links += value.count(marker)
            block["value"] = value.replace(marker, f'linktype="document" id="{doc.pk}"')
    if images != 1 or links != 1:
        raise CommandError(f"Expected one diagram and one document for {slug}")
    page.content = item["content"]
    page.content.stream_block.clean(page.content)


class Command(BaseCommand):
    help = "Check an approved article ZIP on stdin. Add --publish to commit all revisions."

    def add_arguments(self, parser):
        parser.add_argument("--sha256", required=True)
        parser.add_argument("--publish", action="store_true")

    @transaction.atomic
    def handle(self, sha256, publish, **options):
        raw = sys.stdin.buffer.read()
        if hashlib.sha256(raw).hexdigest() != sha256:
            raise CommandError("Archive checksum mismatch")
        site = Site.objects.get(is_default_site=True)
        if SEOSettings.objects.select_for_update().get(site=site).indexing:
            raise CommandError("Expected indexing to be disabled")
        journal = Journal.objects.child_of(site.root_page).select_for_update().get(slug="articles")
        with ZipFile(io.BytesIO(raw)) as archive:
            items = json.loads(archive.read("articles.json"))
            if not items or any(slug != slugify(slug) or not slug for slug in items):
                raise CommandError("Invalid article slugs")
            if archive.testzip():
                raise CommandError("Damaged archive")
            pages = [prepare_page(journal, slug, item) for slug, item in items.items()]
            for page in pages:
                item = items[page.slug]
                for field in ("title", "lead", "seo_title"):
                    setattr(page, field, item[field])
                page.search_description = item["description"]
                page.body = ""
                if publish:
                    bind_files(page, item, archive)
                    if page.pk is None:
                        journal.add_child(instance=page)
                    page.full_clean()
                    revision = page.save_revision()
                    revision.publish()
                    page.refresh_from_db()
                    if not page.live or page.live_revision_id != revision.pk:
                        raise CommandError(f"Publication failed for {page.slug}")
                    self.stdout.write(f"{page.slug} revision={revision.pk}")
        self.stdout.write(f"{len(pages)} articles {'published' if publish else 'checked'}")
