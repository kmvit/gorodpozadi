import re
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from forum.models import Post, Section, Topic
from .models import Notification, Profile, Registration


class CommunityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.writer = get_user_model().objects.create_user("writer")
        self.reader = get_user_model().objects.create_user("reader", email="private@example.org")
        self.topic = Topic.objects.create(section=Section.objects.first(), title="Окна", visible=True)
        self.client.force_login(self.reader)

    def test_registration(self):
        self.client.logout()
        self.client.post("/register/", {"email": "new@example.org"})
        url = urlsplit(re.search(r"http[^\s]+", mail.outbox[0].body)[0]).path
        self.assertFalse(get_user_model().objects.filter(username="member").exists())
        self.assertContains(self.client.get(url), "Почта подтверждена")
        password = "garden-porch-9980!"
        response = self.client.post(url, {"username":"member","password1":password,"password2":password}, follow=True)
        self.assertContains(response, "Личный кабинет")
        self.assertTrue(Profile.objects.filter(verified_email="new@example.org").exists())
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 400)
        self.client.post("/register/", {"email":"old@example.org"})
        url = urlsplit(re.search(r"http[^\s]+", mail.outbox[-1].body)[0]).path
        Registration.objects.update(expires=timezone.now()-timedelta(seconds=1))
        self.assertEqual(self.client.get(url).status_code, 400)

    def test_profile(self):
        with TemporaryDirectory() as root, self.settings(MEDIA_ROOT=root):
            with (Path(settings.PROJECT_DIR) / "static/img/house.webp").open("rb") as avatar:
                self.client.post("/account/", {"name":"Сосед", "bio":"Сад", "avatar":avatar})
            self.assertTrue(Profile.objects.get(user=self.reader).avatar.path.endswith(".webp"))
            self.client.post(reverse("bookmarks",args=[self.topic.pk]))
            self.assertContains(self.client.get("/account/"), "Окна")
            self.client.logout()
            response = self.client.get(reverse("member", args=[self.reader.pk]))
            self.assertContains(response, "Сосед")
            self.assertNotContains(response, "private@example.org")
            self.assertNotContains(response, "Окна")

    def test_only_approved_replies_notify(self):
        self.client.post(reverse("subscriptions",args=[self.topic.pk]))
        post = Post.objects.create(topic=self.topic, author=self.writer, body="Проверьте замеры")
        self.assertFalse(Notification.objects.exists())
        post.approved = True
        post.save()
        post.save()
        Post.objects.create(topic=self.topic, author=self.reader, body="Спасибо", approved=True)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertContains(self.client.get("/account/"), "Проверьте замеры")
        self.client.post("/account/read/")
        self.assertTrue(Notification.objects.get().read)
        post.approved = False
        post.save()
        self.assertNotContains(self.client.get("/account/"), "Проверьте замеры")

    def test_quote_and_vote(self):
        other = Topic.objects.create(section=self.topic.section, title="Другое", visible=True)
        post = Post.objects.create(topic=self.topic, author=self.writer, body="Замеры", approved=True)
        reaction = reverse("helpful", args=[post.pk])
        self.assertEqual(self.client.get(reaction).status_code, 405)
        self.client.post(reaction)
        self.assertEqual(post.likes.count(), 1)
        self.client.post(reaction)
        self.assertFalse(post.likes.exists())
        data = {"quote":post.pk, "body":"Ответ"}
        self.assertEqual(self.client.post(reverse("reply",args=[other.pk]), data).status_code, 404)
        self.client.post(reverse("reply", args=[self.topic.pk]), data)
        answer = Post.objects.get(author=self.reader)
        self.assertEqual(answer.quote_id, post.pk)
        answer.approved = True
        answer.save()
        self.assertContains(self.client.get(reverse("discussion", args=[self.topic.pk])), "<blockquote>")
        post.approved = False
        post.save()
        self.assertNotContains(self.client.get(reverse("discussion", args=[self.topic.pk])), "Замеры")
