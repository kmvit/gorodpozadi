from datetime import time, timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from editorial.models import DeskSettings, Job, Plan
from editorial.worker import quota, run_one, tick
from forum.models import Topic
from home.models import Article
from .models import Agent, Draft, ForumAutomation, Run
from .service import enqueue, in_window


class AutomationTests(TestCase):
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
        cls.editor = get_user_model().objects.create_superuser("moderator")
        cls.topic = Topic.objects.filter(section__slug="systems").get()
        cls.cfg = DeskSettings.load()
        cls.cfg.codex = True
        cls.cfg.save()
        cls.settings = ForumAutomation.load()
        cls.settings.enabled = True
        cls.settings.save()
        Agent.objects.update(enabled=True,limit=3)
        cls.agent = Agent.objects.get(name="Помощник по эксплуатации")

    def setUp(self):
        self.client.force_login(self.editor)
        binary = patch("editorial.codex.executable",return_value="codex")
        binary.start()
        self.addCleanup(binary.stop)
        runner = patch("editorial.codex.run",side_effect=self.stub)
        self.runner = runner.start()
        self.addCleanup(runner.stop)

    def stub(self, prompt, schema, model, usage):
        usage.update(input_tokens=314,output_tokens=52)
        return {"title":"Отопление дома", "body":"Расскажите о режиме проживания.",
                "expert":False, "checks":"Проверить источники."}

    def generate(self, agent=None, **source):
        run=enqueue(agent or self.agent,self.topic.section,user=self.editor,**source)
        self.assertTrue(run_one())
        run.refresh_from_db()
        self.assertEqual(run.job.state,"ready",run.job.result)
        return run.draft

    def test_review(self):
        draft=self.generate(topic=self.topic)
        self.assertEqual(draft.run.input_tokens,314)
        self.assertFalse(self.topic.posts.exists())
        resp=self.client.get("/admin/forum-agents/?tab=review")
        self.assertContains(resp,"Расскажите о режиме")
        self.client.post("/admin/forum-agents/", {"draft":draft.pk,"action":"publish","body":"Какая площадь дома?"})
        self.assertEqual(self.topic.posts.count(),1)
        self.assertIn("ИИ ·",self.topic.posts.first().body)
        self.assertEqual(draft.publish(self.editor), self.topic.posts.first())
        self.assertContains(self.client.get("/admin/forum-agents/?tab=history"),"Ответ опубликован")
        self.assertEqual(quota(self.cfg,"draft"),self.cfg.codex_limit-1)

    def test_source_change(self):
        draft=self.generate(topic=self.topic)
        self.topic.posts.create(body="Уже ответили", author=self.editor,approved=True)
        self.assertIsNone(draft.publish(self.editor))
        self.assertEqual(self.topic.posts.count(),1)

    def test_expert(self):
        self.topic.body="Газовый котёл"
        self.topic.save()
        draft=self.generate(topic=self.topic)
        self.assertTrue(draft.needs_expert)
        self.assertIsNone(draft.publish(self.editor))
        self.client.post("/admin/forum-agents/",{"draft":draft.pk,"action":"publish",
                         "body":"Обратитесь к специалисту.","checked":"on"})
        self.assertEqual(self.topic.posts.count(),1)

    def test_article(self):
        editor=Agent.objects.get(mode="start")
        page=Article.objects.get(slug="budget")
        draft=self.generate(editor,article=page)
        topic=draft.publish(self.editor)
        self.assertEqual(topic.page_id,page.pk)
        self.assertFalse(topic.seo_approved)
        self.assertIn("ИИ ·",topic.body)
        with self.assertRaises(ValueError):
            enqueue(self.agent,topic.section,topic=topic,user=self.editor)
        other=Article.objects.get(slug="land")
        next_draft=self.generate(editor,article=other)
        other.unpublish()
        self.assertIsNone(next_draft.publish(self.editor))

    def test_limits_and_schedule(self):
        self.agent.automatic=True
        self.agent.start=self.agent.end=time(9)
        self.agent.cost=30
        self.agent.save()
        self.settings.daily_budget=30
        self.settings.save()
        self.topic.created=timezone.now()-timedelta(days=2)
        self.topic.save()
        tick()
        tick()
        self.assertEqual(Run.objects.count(),1)
        with self.assertRaises(ValueError):
            enqueue(self.agent,self.topic.section,topic=self.topic,user=self.editor)
        self.agent.enabled=False
        self.agent.save()
        run_one()
        self.runner.assert_not_called()
        self.assertFalse(Draft.objects.exists())

    def test_summary_redaction(self):
        self.topic.posts.create(author=self.editor,body="Поддерживаем +12, почта test@example.ru",
                                approved=True)
        self.topic.posts.create(author=self.editor,body="Скрытый текст")
        draft=self.generate(Agent.objects.get(mode="summary"),topic=self.topic)
        prompt=self.runner.call_args.args[0]
        self.assertIn("Поддерживаем",prompt)
        self.assertNotIn("test@example",prompt)
        self.assertNotIn("Скрытый текст",prompt)
        self.assertIsNotNone(draft.publish(self.editor))

    def test_idea(self):
        draft=self.generate(Agent.objects.get(mode="idea"))
        plan=draft.publish(self.editor)
        self.assertIsInstance(plan,Plan)
        self.assertFalse(plan.article_id)
        self.assertFalse(self.topic.posts.exists())

    def test_kill_switch(self):
        job=enqueue(self.agent,self.topic.section,topic=self.topic,user=self.editor).job
        self.client.post("/admin/forum-agents/",{"action":"stop"})
        job.refresh_from_db()
        self.assertEqual(job.state,"cancelled")
        self.assertFalse(run_one())
        self.runner.assert_not_called()

    def test_dashboard_permissions(self):
        self.assertContains(self.client.get("/admin/forum-agents/"),"Составитель итогов")
        self.client.force_login(get_user_model().objects.create_user("reader"))
        self.assertEqual(self.client.get("/admin/forum-agents/").status_code,302)

    def test_schedule_window_and_no_duplicate_on_rerun(self):
        agent = self.agent
        agent.start,agent.end = time(22),time(6)
        midnight=timezone.localtime().replace(hour=0,minute=30)
        self.assertTrue(in_window(agent,midnight))
        self.assertFalse(in_window(agent,midnight.replace(hour=12)))
        agent.start=agent.end
        agent.automatic=True
        agent.save()
        self.topic.created=timezone.now()-timedelta(days=2)
        self.topic.save()
        tick()
        run_one()
        Job.objects.update(created=timezone.now()-timedelta(days=1))
        tick()
        self.assertEqual(self.runner.call_count,1)
        self.assertEqual(Run.objects.count(),1)

    def test_reject_and_global_disable(self):
        draft=self.generate(topic=self.topic)
        self.client.post("/admin/forum-agents/", {"draft":draft.pk,"action":"reject"})
        self.assertIsNone(draft.publish(self.editor))
        self.assertEqual(Job.objects.get(pk=draft.run.job_id).state,"discarded")
        self.assertFalse(self.topic.posts.exists())

    def test_role_settings(self):
        from django.urls import reverse
        edit = reverse("wagtailsnippets_agents_agent:edit",args=[self.agent.pk])
        self.assertContains(self.client.get(edit),'name="automatic"')
        panel = reverse("wagtailsettings:edit",args=["agents","forumautomation",self.settings.pk])
        self.assertContains(self.client.get(panel),'name="daily_budget"')
