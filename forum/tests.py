from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Section, Topic


class BoardTests(TestCase):
    def setUp(self):
        self.section = Section.objects.get(slug="build")
        self.reader = get_user_model().objects.create_user("reader")
        self.topic = Topic.objects.create(section=self.section, title="Как выбрать участок?", visible=True)
        self.url = reverse("discussion", args=[self.topic.pk])

    def test_guest_and_moderation(self):
        data = {"title":"Сколько стоит крыша?", "section":self.section.pk, "body":"Два ската"}
        self.assertEqual(self.client.post(reverse("new_topic"), data).status_code, 302)
        self.assertEqual(Topic.objects.count(), 1)
        self.client.force_login(self.reader)
        response = self.client.post(reverse("new_topic"), data, follow=True)
        self.assertContains(response, "на модерацию")
        question = Topic.objects.get(author=self.reader)
        self.assertFalse(question.visible)
        self.assertEqual(self.client.get(reverse("discussion", args=[question.pk])).status_code, 404)
        self.assertNotContains(self.client.get("/forum/?q=крыша"), question.title)
        question.visible = True
        question.save()
        self.assertContains(self.client.get("/forum/build/?q=СКАТА"), question.title)
        self.assertNotContains(self.client.get("/forum/land/"), question.title)

    def test_reply_visibility_and_closed_topics(self):
        self.client.force_login(self.reader)
        endpoint = reverse("reply", args=[self.topic.pk])
        self.client.post(endpoint, {"body":"   "})
        self.assertFalse(self.topic.posts.exists())
        self.client.post(endpoint, {"body":"Уточните регион"})
        self.assertNotContains(self.client.get(self.url), "Уточните регион")
        self.assertContains(self.client.get("/forum/?tab=open"), self.topic.title)
        self.topic.posts.update(approved=True)
        self.assertContains(self.client.get(self.url), "Уточните регион")
        self.assertNotContains(self.client.get("/forum/?tab=open"), self.topic.title)
        self.topic.closed = True
        self.topic.save()
        self.assertEqual(self.client.post(endpoint, {"body":"Ответ"}).status_code, 404)

    def test_pagination_and_wagtail(self):
        Topic.objects.bulk_create([Topic(section=self.section, visible=True, title=f"Вопрос {i}") for i in range(17)])
        self.assertContains(self.client.get("/forum/?tab=popular"), 'page=2')
        self.client.force_login(get_user_model().objects.create_superuser("moderator"))
        for model in ("topic", "section", "post"):
            response = self.client.get(f"/admin/snippets/forum/{model}/")
            self.assertEqual(response.status_code, 200)
