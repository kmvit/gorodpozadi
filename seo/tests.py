import json
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree

from bs4 import BeautifulSoup
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from wagtail.models import Site, PageViewRestriction

from forum.models import Topic, Post
from home.models import Article
from .models import SEOSettings


class SEOTests(TestCase):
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
        cls.site = Site.objects.get(is_default_site=True)
        cls.cfg = SEOSettings.for_site(cls.site)
        cls.cfg.origin = "https://example.org"
        cls.cfg.save()
        cls.story = Article.objects.get(slug="house")
        cls.topic = Topic.objects.first()

    def html(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        return BeautifulSoup(response.content, "html.parser")

    def locations(self, url="/sitemap.xml"):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return [node.text for node in ElementTree.fromstring(response.content).findall(".//{*}loc")]

    def test_map_and_robots(self):
        robots = self.client.get("/robots.txt")
        self.assertContains(robots, "Sitemap: https://example.org/sitemap.xml")
        urls = self.locations()
        self.assertEqual(len(urls), len(set(urls)))
        self.assertIn("https://example.org/topics/land/", urls)
        self.assertIn("https://example.org/articles/house/", urls)
        self.assertIn("https://example.org/tools/compare/", urls)
        self.assertFalse(any("/account/" in url or "/search/" in url or "/forum/topics/" in url for url in urls))
        with patch("seo.views.LIMIT", 10):
            parts = self.locations()
            self.assertIn("https://example.org/sitemap-1.xml", parts)
            self.assertEqual([url for part in parts for url in self.locations(part.split(".org")[1])], urls)

    def test_page_privacy(self):
        self.story.noindex = True
        self.story.save_revision().publish()
        private = Article.objects.get(slug="land")
        PageViewRestriction.objects.create(page=private, restriction_type="login")
        Article.objects.get(slug="life").unpublish()
        urls = self.locations()
        for slug in ("house", "land", "life"):
            self.assertNotIn(f"https://example.org/articles/{slug}/", urls)
        self.assertEqual(self.html(self.story.url).find("meta", attrs={"name":"robots"})["content"], "noindex,follow")

    def test_canonical_graph_and_links(self):
        doc = self.html("/articles/house/?utm_source=test&calc-a=75")
        self.assertEqual([el["href"] for el in doc.select('link[rel="canonical"]')], ["https://example.org/articles/house/"])
        self.assertEqual(doc.select_one('[property="og:type"]')["content"], "article")
        graph = json.loads(doc.select_one('[type="application/ld+json"]').string)["@graph"]
        self.assertEqual({item["@type"] for item in graph}, {"Article", "BreadcrumbList", "WebSite", "WebPage"})
        self.assertTrue(doc.select('.reading a[href="/topics/build/"]'))
        self.assertNotIn(self.story.url, [a["href"] for a in doc.select(".related a")])
        self.cfg.links = False
        self.cfg.save()
        self.assertFalse(self.html(self.story.url).select(".related a"))

    def test_overrides_and_integrations(self):
        self.cfg.routes = [("route", {"path": "/tools/house/", "seo_title": "Расчёт дома",
                            "in_sitemap": False, "search_description":"Проверка суммы"})]
        self.cfg.yandex = "abc123"
        self.cfg.google = "test_123"
        self.cfg.metrica = True
        with self.assertRaises(ValidationError):
            self.cfg.full_clean()
        self.cfg.counter = "1234567"
        self.cfg.full_clean()
        self.cfg.save()
        doc = self.html("/")
        self.assertEqual(doc.select_one('meta[name="yandex-verification"]')["content"], "abc123")
        self.assertIsNotNone(doc.select_one('script[data-counter="1234567"]'))
        self.assertIn("Расчёт дома", self.html("/tools/house/").title.text)
        self.assertNotIn("https://example.org/tools/house/", self.locations())
        for path in ("/login/", "/register/", "/search/?query=test", "/forum/?q=test", "/articles/?section=land"):
            doc = self.html(path)
            self.assertFalse(doc.select("script[data-counter]"))
            self.assertEqual(len(doc.select('meta[name="robots"]')), 1)
            self.assertIn("noindex", doc.select_one('meta[name="robots"]')["content"])

    def test_topic_and_escaping(self):
        url = reverse("discussion", args=[self.topic.pk])
        self.topic.body = "Ответ </script><script>alert(1)</script>"
        self.topic.seo_approved = True
        self.topic.save()
        Post.objects.create(author=get_user_model().objects.create_user("test"), topic=self.topic, body="Не показывать")
        doc = self.html(url)
        self.assertNotIn("Не показывать", str(doc))
        self.assertNotIn("<script>alert", str(doc))
        graph = json.loads(doc.select_one('[type="application/ld+json"]').string)["@graph"]
        self.assertTrue(any(x["@type"] == "DiscussionForumPosting" for x in graph))
        self.assertIn(self.cfg.origin + url, self.locations())
        self.topic.closed = True
        self.topic.save()
        self.assertNotIn(self.cfg.origin + url, self.locations())
        self.assertFalse(self.html(url).select('script[type="application/ld+json"]'))

    def test_editor_and_switches(self):
        self.client.force_login(get_user_model().objects.create_superuser("editor"))
        path = reverse("wagtailsettings:edit", args=["seo", "seosettings", self.site.pk])
        self.assertContains(self.client.get(path), 'name="indexing"')
        self.assertContains(self.client.get(reverse("wagtailadmin_pages:edit", args=[self.story.pk])), 'name="canonical"')
        self.cfg.indexing = False
        self.cfg.save()
        self.assertEqual(self.locations(), [])
        self.assertNotContains(self.client.get("/robots.txt"), "Sitemap:")
        self.cfg.sitemap = False
        self.cfg.save()
        self.assertEqual(self.client.get("/sitemap.xml").status_code, 404)

    def test_published_override_and_local_port(self):
        self.cfg.origin = ""
        self.cfg.save()
        self.story.canonical = "/articles/budget/"
        self.story.og_title = "Описание для карточки"
        rev = self.story.save_revision()
        path = self.story.url
        self.assertIn("http://testserver" + path, self.locations())
        rev.publish()
        doc = self.html(path)
        self.assertEqual(doc.select_one('[property="og:title"]')["content"], self.story.og_title)
        self.assertNotIn("http://testserver" + path, self.locations())
        self.assertEqual(doc.select_one('link[rel="canonical"]')["href"], "http://testserver/articles/budget/")

    def test_pagination_and_route_noindex(self):
        Topic.objects.bulk_create([Topic(title=f"Вопрос {i}", visible=True, section=self.topic.section)
                                   for i in range(16)])
        doc = self.html("/forum/?page=2&utm_source=example")
        self.assertEqual(doc.select_one('link[rel="canonical"]')["href"], self.cfg.origin + "/forum/?page=2")
        self.cfg.tools = False
        self.cfg.forum = False
        self.cfg.save()
        self.assertFalse(any("/tools/" in url or "/forum/" in url for url in self.locations()))
        for path in ("/tools/heat/", "/forum/"):
            self.assertIn("noindex", self.html(path).select_one('meta[name=robots]')["content"])
