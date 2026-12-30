"""Publish the reviewed portal documents, keeping contact details out of Git."""
import json
import sys
from pathlib import Path
from string import Template

from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import transaction
from django.utils.html import escape
from wagtail.models import Page, Site

from home.models import HomePage, InfoPage
from seo.models import SEOSettings

CONTENT = Path(__file__).resolve().parents[2] / "content" / "info.json"
BASE = {"rules": 60, "about": 56, "contacts": 57, "privacy": 58, "terms": 59,
        "cookies": 61, "consent": 62, "editorial": None, "authors": None, "editorial-policy": None}


class Command(BaseCommand):
    help = "Read owner, dative and email as JSON on stdin. Dry run unless --publish is given."

    def add_arguments(self, parser):
        parser.add_argument("--publish", action="store_true")

    @transaction.atomic
    def handle(self, publish, **options):
        contact = json.load(sys.stdin)
        validate_email(contact["email"])
        fields = {k: escape(contact[k].strip()) for k in ("owner", "dative", "email")}
        items = json.loads(CONTENT.read_text())
        if not all(fields.values()) or sorted(p["slug"] for p in items) != sorted(BASE):
            raise CommandError("Incomplete publication")
        site = Site.objects.get(is_default_site=True, hostname="gorodpozadi.ru")
        home = HomePage.objects.get(pk=site.root_page_id)
        cfg = SEOSettings.objects.select_for_update().get(
            site=site, origin="https://gorodpozadi.ru", counter="116392365")
        for item in items:
            slug = item["slug"]
            current = Page.objects.child_of(home).select_for_update().filter(slug=slug).first()
            if (current.latest_revision_id if current else None) != BASE[slug]:
                raise CommandError(f"Review newer revision of {slug}")
            if current:
                page = InfoPage.objects.get(pk=current.pk)
                if page.locked or page.current_workflow_state or page.go_live_at or page.expire_at:
                    raise CommandError(f"Check lock, workflow or schedule for {slug}")
            else:
                page = InfoPage(slug=slug, live=False)
            for name in ("title", "seo_title", "search_description", "noindex"):
                setattr(page, name, item[name])
            page.in_sitemap = not page.noindex
            page.body = Template(item["body"]).substitute(fields)
            if not page.pk:
                home.add_child(instance=page)
            page.full_clean()
            revision = page.save_revision()
            if publish:
                revision.publish()
                page.refresh_from_db()
                if not page.live or page.live_revision_id != revision.pk:
                    raise CommandError(f"Publication failed for {slug}")
            self.stdout.write(f"{slug} revision={revision.pk}")
        if publish:
            cfg.metrica = cfg.goals = True
            cfg.save(update_fields=["metrica", "goals"])
        else:
            transaction.set_rollback(True)
        self.stdout.write("Published and enabled analytics" if publish else "Checked without publishing")
