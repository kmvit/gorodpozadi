from home.models import HomePage

from wagtail.models import Page, Site
from wagtail.test.utils import WagtailPageTestCase


class HomeSetUpTests(WagtailPageTestCase):
    """
    Tests for basic page structure setup and HomePage creation.
    """

    def test_root_create(self):
        root_page = Page.objects.get(pk=1)
        self.assertIsNotNone(root_page)

    def test_homepage_create(self):
        root_page = Page.objects.get(pk=1)
        homepage = HomePage(title="Home")
        root_page.add_child(instance=homepage)
        self.assertTrue(HomePage.objects.filter(title="Home").exists())


class HomeTests(WagtailPageTestCase):
    """
    Tests for homepage functionality and rendering.
    """

    def setUp(self):
        """
        Create a homepage instance for testing.
        """
        root_page = Page.get_first_root_node()
        Site.objects.create(hostname="testsite", root_page=root_page, is_default_site=True)
        self.homepage = HomePage(title="Home")
        root_page.add_child(instance=self.homepage)

    def test_homepage_is_renderable(self):
        self.assertPageIsRenderable(self.homepage)

    def test_homepage_template_used(self):
        response = self.client.get(self.homepage.url)
        self.assertTemplateUsed(response, "home/home_page.html")


class PortalTests(WagtailPageTestCase):
    def test_only_visible_topics_and_approved_replies(self):
        from django.contrib.auth import get_user_model
        from forum.models import Section, Topic

        section = Section.objects.first()
        Topic.objects.create(section=section, title="Скрытая тема")
        topic = Topic.objects.create(section=section, visible=True, title="Вопрос читателя")
        user = get_user_model().objects.create_user("reader")
        topic.posts.create(author=user, body="Скрытый ответ")
        topic.posts.create(author=user, body="Видимый ответ", approved=True)
        response = self.client.get("/")
        self.assertContains(response, "Вопрос читателя")
        self.assertNotContains(response, "Скрытая тема")
        self.assertContains(response, "Ответов 1")
        response = self.client.get(f"/forum/topics/{topic.pk}/")
        self.assertNotContains(response, "Скрытый ответ")
        self.assertContains(response, "Видимый ответ")

    def test_calculators(self):
        for slug, values, total in [
            ("house", [100, 60000, 800000], 6800000),
            ("heat", [150, 6], 900),
            ("compare", [6000000, 800000, 6500000, 100000], 200000),
        ]:
            with self.subTest(slug=slug):
                response = self.client.get(f"/tools/{slug}/", dict(zip("abcd", values)))
                self.assertEqual(list(response.context["results"].values())[-1], total)
