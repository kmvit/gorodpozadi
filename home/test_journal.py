from io import StringIO
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from wagtail.models import PageViewRestriction

from .models import Article, Journal


class JournalTests(TestCase):
    @classmethod
    def setUpClass(cls):
        media = TemporaryDirectory()
        cls.addClassCleanup(media.cleanup)
        settings = override_settings(MEDIA_ROOT=media.name)
        settings.enable()
        cls.addClassCleanup(settings.disable)
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        with override_settings(DEBUG=True):
            call_command("demo_home")
            call_command("demo_guide")
            call_command("demo_categories", stdout=StringIO())
        cls.journal = Journal.objects.get()

    def test_journal_and_pagination(self):
        response = self.client.get("/articles/")
        self.assertEqual(len(response.context["link_categories"]), 8)
        self.assertEqual(response.context["articles"].paginator.count, 14)
        self.assertContains(response, 'class="journal-card"', count=9)
        response = self.client.get("/articles/?page=2&utm_source=test")
        self.assertContains(response, 'class="journal-card"', count=5)
        self.assertContains(response, '<link rel="canonical" href="http://testserver/articles/?page=2">')
        self.assertEqual(self.client.get("/articles/?page=100").status_code, 404)

    def test_filter_and_sort(self):
        journal = self.journal
        journal.per_page = 6
        journal.save_revision().publish()
        response = self.client.get("/articles/?category=build&order=title")
        self.assertEqual(response.context["articles"].paginator.count, 8)
        self.assertContains(response, 'rel="next" href="?category=build&amp;order=title&amp;page=2#results"')
        self.assertContains(response, 'content="noindex,follow"')
        filtered = self.client.get("/articles/?category=heat")
        self.assertContains(filtered, 'class="journal-card"', count=4)
        self.assertEqual(self.client.get("/articles/?section=land").context["articles"].paginator.count, 2)

    def test_public_search(self):
        call_command("update_index", verbosity=0)
        for url, query in (("/articles/", "КОТЕЛ"), ("/search/", "котёл"), ("/articles/", "котё")):
            result = self.client.get(url, {"query": query, "category":"heat"})
            self.assertContains(result, 'href="/articles/boiler/"')
            self.assertContains(result, 'name="robots" content="noindex,')
        self.assertContains(self.client.get("/articles/", {"query":"отопление"}), 'class="journal-card"', count=4)
        self.assertContains(self.client.get("/articles/", {"query":"котёл","category":"land"}), "Искать во всех рубриках")
        PageViewRestriction.objects.create(page=Article.objects.get(slug="boiler"), restriction_type="login")
        self.assertNotContains(self.client.get("/articles/", {"query":"котёл"}), 'href="/articles/boiler/"')
        Article.objects.get(slug="house").unpublish()
        self.assertNotContains(self.client.get("/search/", {"query":"дом"}), 'href="/articles/house/"')

    def test_journal_admin(self):
        self.client.force_login(get_user_model().objects.create_superuser("journal-editor"))
        response = self.client.get(reverse("wagtailadmin_pages:edit", args=[self.journal.pk]))
        for name in ("sketch", "intro", "per_page", "placeholder", "show_excerpt"):
            self.assertContains(response, f'name="{name}"')
