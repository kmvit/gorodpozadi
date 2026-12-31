import json
from datetime import timedelta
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

from accounts.models import Profile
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

    def test_home_and_listing_titles(self):
        home = self.html("/")
        self.assertEqual([h.text for h in home.select("h1")], ["Строительство и жизнь за городом"])
        self.assertEqual(home.select_one(".hero h2").text, self.story.title)
        self.assertIn("Строительство частного дома", home.title.text)
        self.assertNotEqual(self.html("/topics/life/").title.text, self.html("/articles/life/").title.text)
        self.assertNotEqual(self.html("/topics/build/").title.text, self.html("/forum/build/").title.text)
        self.assertIn("noindex", self.html("/topics/build/?order=title").select_one('meta[name=robots]')["content"])

    def test_first_page_and_invalid_numbers(self):
        for path in ("/articles/", "/forum/", "/forum/build/", reverse("discussion", args=[self.topic.pk]), "/search/"):
            with self.subTest(path=path):
                self.assertRedirects(self.client.get(path + "?page=1"), path, status_code=301)
                for number in ("-1", "0", "999", "xyz"):
                    self.assertEqual(self.client.get(path, {"page": number}).status_code, 404)
        self.assertRedirects(self.client.get("/articles/?order=title&page=1&category=build"),
                             "/articles/?order=title&category=build", status_code=301)
        self.assertEqual(self.html("/articles/?page=2").select_one('a[rel="prev"]')["href"], "/articles/#results")
        self.cfg.indexing = False
        self.cfg.save()
        doc = self.html("/articles/?page=2")
        self.assertEqual(doc.select_one('link[rel="canonical"]')["href"], self.cfg.origin + "/articles/?page=2")
        self.assertIn("noindex", doc.select_one('meta[name=robots]')["content"])
        self.assertFalse(doc.select('script[type="application/ld+json"]'))

    def test_structured_lists_and_tools(self):
        for path in ("/articles/?page=2", "/topics/", "/topics/build/", "/tools/"):
            doc = self.html(path)
            graph = json.loads(doc.select_one('[type="application/ld+json"]').string)["@graph"]
            self.assertTrue(graph[0]["publisher"]["logo"].endswith("/img/gp.svg"))
            listing = graph[1]["mainEntity"]
            self.assertEqual(listing["@type"], "ItemList")
            self.assertTrue(listing["itemListElement"])
            for item in listing["itemListElement"]:
                self.assertIsNotNone(doc.find("a", href=item["url"].removeprefix(self.cfg.origin)))
        doc = self.html("/tools/heat/")
        graph = json.loads(doc.select_one('[type="application/ld+json"]').string)["@graph"]
        self.assertEqual(graph[1]["mainEntity"]["@type"], "WebApplication")
        self.assertEqual(graph[1]["mainEntity"]["name"], doc.h1.get_text(strip=True))

    def test_paginated_editor_overrides(self):
        section = self.topic.section
        section.seo_title = "Обсуждения владельцев домов"
        section.canonical = "/forum/"
        section.save()
        Topic.objects.bulk_create([Topic(title=f"Вопрос {i}", visible=True, section=section)
                                   for i in range(16)])
        path = reverse("forum_section", args=[section.slug])
        doc = self.html(path + "?page=2")
        self.assertIn(section.seo_title + " · Страница 2", doc.title.text)
        self.assertEqual(doc.select_one('link[rel="canonical"]')["href"], self.cfg.origin + "/forum/")
        self.assertNotIn(self.cfg.origin + path, self.locations())

    def test_forum_author_urls_match_public_attribution(self):
        User = get_user_model()
        editor = User.objects.create_user("editor", is_active=False)
        writer = User.objects.create_user("writer", is_active=False)
        reader = User.objects.create_user("reader")
        for user in (editor, writer, reader):
            Profile.objects.create(user=user, name=user.username, bio="Редакционная дискуссия")
        self.topic.author = editor
        self.topic.body = "Что проверить?"
        self.topic.seo_approved = True
        self.topic.save()
        for user in (writer, reader):
            Post.objects.create(topic=self.topic, author=user, body=user.username, approved=True)
        doc = self.html(reverse("discussion", args=[self.topic.pk]))
        graph = json.loads(doc.select_one('[type="application/ld+json"]').string)["@graph"]
        thread = next(item for item in graph if item["@type"] == "DiscussionForumPosting")
        comments = {item["text"]: item["author"] for item in thread["comment"]}
        self.assertEqual(thread["author"]["@type"], "Organization")
        self.assertEqual(thread["author"]["url"], self.cfg.origin + "/")
        self.assertEqual(comments["writer"], thread["author"])
        self.assertEqual(comments["reader"]["url"], self.cfg.origin + reverse("member", args=[reader.pk]))
        self.assertEqual(len(doc.select('.conversation a.member-link[href="/"]')), 2)
        self.assertIn(f"Редакция «{self.cfg.brand}»", doc.get_text())
        self.assertIn("имена участников вымышлены", doc.get_text())
        self.assertEqual(self.client.get(reverse("member", args=[writer.pk])).status_code, 404)

    def test_discussion_pagination_and_permalinks(self):
        self.topic.body = "Что нужно проверить?"
        self.topic.seo_approved = True
        self.topic.save()
        user = get_user_model().objects.create_user("reader")
        posts = Post.objects.bulk_create([Post(topic=self.topic, author=user, body=f"Ответ {i}", approved=True)
                                          for i in range(31)])
        path = reverse("discussion", args=[self.topic.pk])
        for post, page_query in ((posts[0], ""), (posts[-1], "?page=2")):
            response = self.client.get(reverse("post_link", args=[post.pk]))
            self.assertEqual(response.url, f"{path}{page_query}#post-{post.pk}")
        doc = self.html(path + "?page=2")
        graph = json.loads(doc.select_one('[type="application/ld+json"]').string)["@graph"]
        topic = next(item for item in graph if item["@type"] == "DiscussionForumPosting")
        self.assertEqual(topic["url"], self.cfg.origin + path + "?page=2")
        self.assertEqual(len(topic["comment"]), 1)
        self.assertEqual(topic["comment"][0]["author"]["url"], self.cfg.origin + reverse("member", args=[user.pk]))

    def test_published_update_date(self):
        published = self.story.first_published_at
        modified = published + timedelta(days=2)
        Article.objects.filter(pk=self.story.pk).update(last_published_at=modified)
        doc = self.html(self.story.url)
        dates = [node["datetime"] for node in doc.select(".meta time")]
        self.assertEqual(len(dates), 2)
        self.assertIn("Обновлено", doc.select_one(".meta").get_text())
        graph = json.loads(doc.select_one('[type="application/ld+json"]').string)["@graph"]
        story = next(item for item in graph if item["@type"] == "Article")
        self.assertEqual(story["dateModified"], modified.isoformat(timespec="seconds"))
