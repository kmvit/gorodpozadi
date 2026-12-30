"""Load an editorial discussion bundle from stdin into an unpopulated forum."""
import json
import sys
from datetime import datetime

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from wagtail.models import Page

from accounts.models import Profile
from forum.models import Post, Section, Topic


STARTERS = {
    1: "Что проверить перед покупкой участка?",
    2: "Чем отапливать дом зимой?",
    3: "Что включить в смету на дом 100 м²?",
}
FIELDS = ("title", "body", "visible", "closed", "seo_approved", "in_sitemap",
          "canonical", "og_description", "og_title", "search_description", "seo_title")


class Command(BaseCommand):
    help = "Import moderated discussions with their displayed dates. Dry run unless --apply."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    @transaction.atomic
    def handle(self, **options):
        bundle = json.load(sys.stdin)
        authors = {}

        def contributor(name):
            if name not in authors:
                username = name.replace(" ", "_")
                User = get_user_model()
                if User.objects.filter(username__iexact=username).exists():
                    raise CommandError(f"Existing account: {username}")
                author = User.objects.create_user(username=username, is_active=False)
                Profile.objects.create(user=author, name=name, bio="Редакционная дискуссия")
                authors[name] = author
            return authors[name]

        editor = contributor(bundle["editor"])
        total = quotes = 0
        for item in bundle["topics"]:
            page = Page.objects.get(url_path=item["url_path"], live=True)
            section = Section.objects.get(slug=item["slug"])
            if not item["visible"]:
                raise CommandError("Expected published discussions only")
            key = item["id"]
            if key in STARTERS:
                topic = Topic.objects.select_for_update().get(pk=key, section=section)
                if (topic.title != STARTERS[key] or topic.body or topic.author_id
                        or topic.page_id not in (None, page.pk) or topic.posts.exists()
                        or not topic.visible or topic.closed):
                    raise CommandError(f"Starter topic {key} has changed")
            else:
                if Topic.objects.filter(page=page).exists():
                    raise CommandError(f"Discussion already exists for {page.url_path}")
                topic = Topic(section=section)
            topic.page = page
            topic.author = editor
            topic.created = datetime.fromisoformat(item["created"])
            for field in FIELDS:
                setattr(topic, field, item[field])
            topic.save()

            posts = {}
            for row in item["posts"]:
                quote = row["quote"]
                if row["id"] in posts or (quote is not None and quote not in posts):
                    raise CommandError("Duplicate post or invalid quote")
                # Publish the archive without sending historical notifications.
                post = Post.objects.create(topic=topic, body=row["body"],
                                           author=contributor(row["name"]), quote=posts.get(quote))
                Post.objects.filter(pk=post.pk).update(
                    created=datetime.fromisoformat(row["created"]), approved=True)
                posts[row["id"]] = post
                quotes += int(quote is not None)
            total += len(posts)
        if not options["apply"]:
            transaction.set_rollback(True)
        self.stdout.write(f"apply={options['apply']} topics={len(bundle['topics'])} "
                          f"posts={total} quotes={quotes} authors={len(authors)}")
