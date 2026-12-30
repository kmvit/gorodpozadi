from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Article, HomePage


class EditorialTests(TestCase):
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
        cls.home = HomePage.objects.get()

    def test_edit_page_and_stream_validation(self):
        admin = get_user_model().objects.create_superuser(username="editor")
        self.client.force_login(admin)
        response = self.client.get(reverse("wagtailadmin_pages:edit", args=[self.home.pk]))
        self.assertEqual(response.status_code, 200)
        for field in ("tools", "navigation", "sections", "footer"):
            stream = getattr(self.home, field)
            self.assertTrue(stream.stream_block.clean(stream))
            self.assertContains(response, f'id="{field}')

    def test_season_and_original_feed(self):
        for season, heading in [("winter", "Зима за городом"), ("summer", "Летний строительный сезон")]:
            with patch("home.models.current_season", return_value=season):
                response = self.client.get("/")
            self.assertContains(response, heading)
            self.assertContains(response, 'class="editorial seasonal"', count=1)
            self.assertEqual(response.context["lead"].slug, "house")
            self.assertEqual([a.slug for a in response.context["fresh"]], ["frame","boiler","drain","life"])
            self.assertContains(response, 'class="topic-grid"')
            self.assertEqual(len(response.context["page"].categories), 8)

    def test_unique_previews_in_every_season(self):
        from bs4 import BeautifulSoup

        source = Article.objects.first()
        source.get_parent().add_child(instance=Article(
            title="Сравнение смет", slug="comparison", cover=source.cover,
            section="build", in_feed=False,
        )).save_revision().publish()
        expected = {article.url for article in Article.objects.live().public()}
        self.assertEqual(len(expected), 15)
        for season in ("winter", "spring", "summer", "autumn"):
            with self.subTest(season=season), patch("home.models.current_season", return_value=season):
                doc = BeautifulSoup(self.client.get("/").content, "html.parser")
                links = [a["href"] for a in doc.select('a[href^="/articles/"]') if a.find("img")]
                self.assertCountEqual(links, expected)

    def test_no_hidden_articles_or_empty_rubrics(self):
        for slug in ("house","project","cottage"):
            Article.objects.get(slug=slug).unpublish()
        response = self.client.get("/")
        self.assertNotContains(response, "/topics/projects/")
        self.assertNotContains(response, 'class="editorial feature"')
        self.assertNotContains(response, "/articles/house/")
        self.assertNotContains(self.client.get("/topics/build/"), "/articles/house/")

    def test_draft_menu_stays_private(self):
        self.home.navigation = [("item", {"label":"Черновой пункт", "address":"/forum/"})]
        revision = self.home.save_revision()
        self.assertNotContains(self.client.get("/forum/"), "Черновой пункт")
        revision.publish()
        self.assertContains(self.client.get("/forum/"), "Черновой пункт")

    def test_pinned_topics_respect_visibility(self):
        from forum.models import Topic
        first, second = Topic.objects.order_by("pk")
        self.home.forum_picks = [("topic", first), ("topic", second)]
        self.home.save_revision().publish()
        self.assertEqual(list(self.client.get("/").context["topics"]), [first, second])
        Topic.objects.filter(pk=first.pk).update(visible=False)
        self.assertEqual(list(self.client.get("/").context["topics"]), [second])

    def test_article_editor_and_calculation(self):
        with override_settings(DEBUG=True):
            call_command("demo_article")
        page = Article.objects.get(slug="house")
        for field in ("content", "calculator", "related"):
            stream = getattr(page, field)
            self.assertTrue(stream.stream_block.clean(stream))
        self.client.force_login(get_user_model().objects.create_superuser(username="author"))
        response = self.client.get(reverse("wagtailadmin_pages:edit", args=[page.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="content')
        self.client.logout()
        response = self.client.get(page.url, {"calc-a": 120, "calc-b": 60000, "calc-c": 800000})
        self.assertEqual(response.context["results"]["Итого"], 8000000)
        self.assertEqual(len(response.context["toc"]), 4)
        self.assertContains(response, 'id="chapter-2"', count=1)
        self.assertContains(response, '6\xa0800\xa0000 ₽')
        self.assertContains(response, '<table>')
        self.assertContains(response, 'data-photo', count=4)
        self.assertContains(response, 'class="inline-photo"', count=2)
        self.assertContains(response, 'alt="План помещений и деревянный макет дома на столе"')
        self.assertContains(response, "forum-invite")
        self.assertContains(self.client.get(reverse("discussion", args=[page.discussion.pk])), page.url)
        page.discussion.visible = False
        page.discussion.save()
        self.assertNotContains(self.client.get(page.url), "forum-invite")

    def test_old_rich_text_and_optional_elements(self):
        page = Article.objects.get(slug="house")
        response = self.client.get(page.url)
        self.assertContains(response, "Возьмём учебный пример")
        self.assertEqual(response.context["toc"], [("chapter-1", "Как сравнить предложения")])
        self.assertNotContains(response, 'id="estimate"')
        page.show_progress = page.show_toc = False
        page.related_title = ""
        page.save_revision().publish()
        response = self.client.get(page.url)
        self.assertNotContains(response, "read-progress")
        self.assertNotContains(response, "В этой статье")
        self.assertNotContains(response, "Читайте также")

    def test_guide(self):
        from .models import TopicPage
        with override_settings(DEBUG=True):
            call_command("demo_guide")
        page = TopicPage.objects.get(slug="build")
        response = self.client.get(page.url)
        self.assertContains(response, '<details name="stage">', count=6)
        self.assertContains(response, 'href="/tools/compare/"')
        self.assertEqual(response.context["feature"].slug, "house")
        self.assertNotIn(response.context["feature"], response.context["listing"])
        by_title = self.client.get(page.url, {"order":"title"}).context["listing"]
        self.assertEqual(by_title, sorted(by_title, key=lambda item: item.title.casefold()))
        self.assertNotContains(self.client.get("/topics/land/"), 'class="guide-steps"')
        Article.objects.get(slug="house").unpublish()
        self.assertNotContains(self.client.get(page.url), 'class="guide-feature"')
        self.client.force_login(get_user_model().objects.create_superuser(username="guide-editor"))
        edit = self.client.get(reverse("wagtailadmin_pages:edit", args=[page.pk]))
        self.assertContains(edit, 'id="guide')

    def test_all_category_guides(self):
        from io import StringIO
        from .models import TopicPage
        from wagtail.images import get_image_model

        with override_settings(DEBUG=True):
            call_command("demo_guide")
            call_command("demo_categories", stdout=StringIO())
            image_count = get_image_model().objects.count()
            call_command("demo_categories", stdout=StringIO())
            self.assertEqual(image_count, get_image_model().objects.count())

        self.client.force_login(get_user_model().objects.create_superuser(username="categories-editor"))
        ids = set()
        for page in TopicPage.objects.exclude(slug="build"):
            with self.subTest(slug=page.slug):
                guide = page.guide[0].value
                self.assertTrue(page.guide.stream_block.clean(page.guide))
                ids.add(guide["sketch"].pk)
                ids.update(step["image"].pk for step in guide["steps"])
                response = self.client.get(page.url)
                self.assertContains(response, '<details name="stage">', count=6)
                self.assertEqual(len(response.context["listing"]), 3)
                self.assertContains(response, 'class="guide-feature"')
                self.assertContains(response, 'class="guide-tools"')
                edit = self.client.get(reverse("wagtailadmin_pages:edit", args=[page.pk]))
                self.assertContains(edit, 'id="guide')
        self.assertEqual(len(ids), 49)
        land = TopicPage.objects.get(slug="land")
        land.guide[0].value["steps"][0]["name"] = "Осмотр земли"
        revision = land.save_revision()
        self.assertEqual(self.client.get(land.url).context["stages"][0][0]["name"], "Границы")
        revision.publish()
        self.assertEqual(self.client.get(land.url).context["stages"][0][0]["name"], "Осмотр земли")
