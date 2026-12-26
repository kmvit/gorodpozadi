from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from forum.models import Section, Topic
from .models import Agent, Draft


class ModerationTests(TestCase):
    def setUp(self):
        self.editor = get_user_model().objects.create_superuser(username="editor")
        self.agent = Agent.objects.get(name="Сметчик")
        self.topic = Topic.objects.create(section=Section.objects.get(slug="costs"),
                                          visible=True, title="Сравнение смет")
        self.draft = Draft.objects.create(agent=self.agent, topic=self.topic,
                                          event_key="v1", body="Включена ли доставка?")

    def test_publication_is_idempotent(self):
        self.agent.enabled = True
        self.agent.save()
        post = self.draft.publish(self.editor)
        self.assertIn("ИИ · Сметчик", post.body)
        self.assertEqual(self.draft.publish(self.editor), post)
        self.assertEqual(self.topic.posts.count(), 1)

    def test_disabled(self):
        self.assertIsNone(self.draft.publish(self.editor))

    def test_no_permission(self):
        with self.assertRaises(PermissionDenied):
            self.draft.publish(get_user_model().objects.create_user(username="reader"))

    def test_changed_topic(self):
        self.agent.enabled = True
        self.agent.save()
        for change in ({"closed": True}, {"visible": False},
                       {"section": Section.objects.get(slug="life")}):
            Topic.objects.filter(pk=self.topic.pk).update(visible=True, closed=False)
            Topic.objects.filter(pk=self.topic.pk).update(**change)
            self.assertIsNone(self.draft.publish(self.editor))
