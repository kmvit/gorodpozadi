import base64
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from wagtail.models import Revision

from home.models import Article, Journal
from .articles import apply, audit
from .codex import run, ARTICLE
from .models import DeskSettings, Job, Keyword, Plan
from .semantics import store
from .worker import enqueue, run_one, tick

DRAFT = {"title":"Проверяем предложения", "lead":"Порядок сравнения смет.",
    "seo_title":"Две сметы", "description":"Сравним цены.", "illustration":"План дома",
    "sections":[{"heading":"Как сравнить", "paragraphs":["<script>bad()</script> проверьте доставку."]}],
    "expenses":[{"name":"Окна","amount":4500}], "expense_note":"Учебные данные", "checks":["Доставка"]}


class EditorTests(TestCase):
    @classmethod
    def setUpClass(cls):
        media = TemporaryDirectory()
        cls.addClassCleanup(media.cleanup)
        cfg = override_settings(MEDIA_ROOT=media.name)
        cfg.enable()
        cls.addClassCleanup(cfg.disable)
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        with override_settings(DEBUG=True):
            call_command("demo_home")
        cls.user = get_user_model().objects.create_superuser("editor")
        cls.journal = Journal.objects.get()
        cls.story = Article.objects.get(slug="budget")
        cls.plan = Plan.objects.create(title="Сравнить сметы", focus="сравнить сметы",
            brief="Проверка", journal=cls.journal, cover=cls.story.cover)
        cls.cfg = DeskSettings.load()

    def setUp(self):
        self.client.force_login(self.user)

    def test_dashboard(self):
        store([("дренаж участка","дренаж участка",100,timezone.localdate())],225)
        for link in ["/admin/editorial/","/admin/editorial/?tab=keywords","/admin/editorial/?tab=queue",
                     reverse("editorial_plan",args=[self.plan.pk]),reverse("wagtailsnippets_editorial_plan:add"),
                     reverse("wagtailsettings:edit",args=["editorial","desksettings",self.cfg.pk])]:
            self.assertEqual(self.client.get(link).status_code,200)
        response = self.client.post("/admin/editorial/",{"action":"plan","keyword":Keyword.objects.first().pk}, follow=True)
        self.assertContains(response, "дренаж участка")
        self.assertIn("дренаж участка",Plan.objects.get(focus="дренаж участка").brief)
        self.client.logout()
        self.assertEqual(self.client.get("/admin/editorial/").status_code,302)

    def test_limits_and_cancel(self):
        with self.assertRaises(ValueError):
            enqueue("collect",self.user,phrase="проверка")
        self.cfg.yandex=True
        self.cfg.yandex_limit=1
        self.cfg.save()
        job=enqueue("collect",self.user,phrase="проверка")
        with self.assertRaises(ValueError):
            enqueue("collect",self.user,phrase="проверка")
        self.client.post("/admin/editorial/",{"action":"cancel","job":job.pk})
        self.assertFalse(run_one())

    @patch("editorial.codex.executable",return_value="codex")
    @patch("editorial.codex.run",return_value=DRAFT)
    def generate(self, process, binary):
        self.cfg.codex=True
        self.cfg.save()
        job=enqueue("draft",self.user,self.plan)
        run_one()
        job.refresh_from_db()
        self.assertEqual(job.state,"ready",job.result)
        return job

    def test_write_and_schedule(self):
        job=self.generate()
        page=apply(job.pk,self.user)
        self.assertFalse(page.live)
        self.assertIn("основному запросу",audit(page,"сравнить сметы")[-1])
        self.assertNotContains(self.client.get("/sitemap.xml"),page.url)
        self.assertNotIn("<script>bad", str(page.content))
        page.go_live_at=timezone.now()+timedelta(days=1)
        revision=page.save_revision()
        revision.publish()
        page.refresh_from_db()
        self.assertFalse(page.live)
        Revision.objects.filter(pk=revision.pk).update(approved_go_live_at=timezone.now()-timedelta(hours=1))
        self.cfg.publish=True
        self.cfg.save()
        with patch("wagtail.actions.publish_revision.timezone.now",return_value=timezone.now()+timedelta(days=2)):
            tick()
        page.refresh_from_db()
        self.assertTrue(page.live)

    def test_update_does_not_replace_live(self):
        self.plan.article=self.story
        self.plan.save()
        job=self.generate()
        apply(job.pk,self.user)
        self.story.refresh_from_db()
        self.assertNotEqual(self.story.title,DRAFT["title"])
        self.assertEqual(self.story.get_latest_revision_as_object().title,DRAFT["title"])

    def test_stale(self):
        job=self.generate()
        self.plan.brief="изменения"
        self.plan.save()
        with self.assertRaises(ValueError):
            apply(job.pk,self.user)

    @patch("editorial.yandex.cloud")
    def test_monitor(self, cloud):
        self.cfg.yandex=True
        self.cfg.domain="example.ru"
        self.cfg.interval=1
        self.cfg.save()
        self.plan.track=True
        self.plan.article=self.story
        self.plan.save()
        def result(n):
            docs="<doc><url>https://other.ru/</url></doc>"*n
            data=f"<root>{docs}<doc><url>https://example.ru/post/</url></doc></root>"
            return {"rawData":base64.b64encode(data.encode()).decode()}
        cloud.side_effect=[result(1),result(8)]
        tick()
        run_one()
        tick()
        self.assertFalse(run_one())
        enqueue("rank",self.user,self.plan)
        run_one()
        self.plan.refresh_from_db()
        self.assertTrue(self.plan.revision_needed)
        self.assertEqual(self.plan.positions.first().delta,-7)

    def test_real_subprocess_contract_offline(self):
        with TemporaryDirectory() as temp:
            cli=Path(temp)/"mock"
            cli.write_text("""#!/usr/bin/env python3
import sys,json,os
assert 'read-only' in sys.argv and '--output-schema' in sys.argv
assert 'WORDSTAT_TOKEN' not in os.environ
assert sys.stdin.read()=='Тестовый текст'
open(sys.argv[sys.argv.index('--output-last-message')+1],'w').write('{"ok":1}')
""")
            cli.chmod(0o700)
            with patch.dict("os.environ",{"EDITORIAL_CODEX_BIN":str(cli),"WORDSTAT_TOKEN":"private"}):
                self.assertEqual(run("Тестовый текст",ARTICLE,""),{"ok":1})

    @patch("editorial.yandex.cloud")
    def test_collection_and_pinned_keyword(self, cloud):
        self.cfg.yandex = True
        self.cfg.save()
        row = Keyword.objects.create(region=225, phrase="утепление дома", volume=0,
            seed="утепление", manual=True, cluster="Тепло")
        cloud.return_value={"results":[{"phrase":"утепление дома","count":"127"}],"totalCount":"600"}
        enqueue("collect",self.user,phrase="утепление")
        run_one()
        row.refresh_from_db()
        self.assertEqual((row.volume,row.cluster),(127,"Тепло"))
        self.assertEqual(Keyword.objects.count(),2)

    @patch("editorial.codex.executable",return_value="codex")
    @patch("editorial.codex.illustrate")
    def test_art_after_preview(self, art, executable):
        job=self.generate()
        self.plan.refresh_from_db()
        image=Article.objects.get(slug="house").cover
        art.return_value=image
        enqueue("art",self.user,self.plan)
        run_one()
        page=apply(job.pk,self.user)
        self.assertEqual(page.cover_id,image.pk)
        self.assertFalse(page.live)

    def test_select_image_and_insert_into_draft(self):
        job = self.generate()
        url = reverse("editorial_plan", args=[self.plan.pk])
        prefix = f"photo-{job.pk}-0-"
        payload = {"action":"picture","section":0,"job":job.pk,prefix+"after":1,
                   prefix+"image":self.story.cover_id,prefix+"alt":"Чертёж дома",
                   prefix+"caption":"Исходный план",prefix+"credit":"Редакция"}
        response = self.client.post(url, payload, follow=True)
        self.assertContains(response, "Исходный план")
        page = apply(job.pk,self.user)
        self.assertEqual(page.content[-1].block_type,"illustration")
        self.assertEqual(page.content[-1].value["image"],self.story.cover)
        self.assertEqual(page.content[-1].value["alt"],"Чертёж дома")

    @patch("editorial.codex.executable",return_value="codex")
    @patch("editorial.codex.illustrate")
    def test_inline_generation_never_changes_cover(self, art, executable):
        job = self.generate()
        slot = job.pictures.create(section=0,prompt="Строительство",alt="Каркас")
        generated = Article.objects.get(slug="frame").cover
        art.return_value = generated
        enqueue("art", self.user, self.plan, picture=slot)
        with self.assertRaises(ValueError):
            apply(job.pk, self.user)
        run_one()
        slot.refresh_from_db()
        self.plan.refresh_from_db()
        self.assertEqual(slot.image,generated)
        self.assertEqual(self.plan.cover,self.story.cover)
        self.assertEqual(apply(job.pk,self.user).content[-1].value["image"],generated)

    def test_codex_diagnostics_hide_raw_errors(self):
        from .codex import failure_reason
        reason = failure_reason(b'{"type":"turn.failed","error":{"message":"model not supported : secret"}}',b"", "sample")
        self.assertIn("Модель sample недоступна",reason)
        self.assertNotIn("secret",reason)
        self.assertIn("авторизацию", failure_reason(None,b"401 Unauthorized",""))
        self.assertIn("лимит", failure_reason(b"",b"usage limit",""))

    def test_quality_checks_and_preview(self):
        job = self.generate()
        page = apply(job.pk,self.user)
        self.assertContains(self.client.get(reverse("editorial_plan",args=[self.plan.pk])),
                            reverse("wagtailadmin_pages:view_draft",args=[page.pk]))
        paragraph = "<p>Если в смете нет доставки, попросите подрядчика отдельно указать её стоимость и условия разгрузки.</p>"
        page.content = [("heading","Кровля"),("text",paragraph),("heading","КРОВЛЯ"),("text",paragraph)]
        notes = " ".join(audit(page))
        self.assertIn("повторяется абзац",notes.lower())
        self.assertIn("повторяются заголовки",notes.lower())
