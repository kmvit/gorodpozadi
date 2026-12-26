import copy
import io
import json
import uuid
from datetime import timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from agents.models import Agent, ForumAutomation, Draft
from agents.service import enqueue as forum_enqueue
from forum.models import Topic
from home.models import Journal, Article
from local_editor.client import Client, Problem
from .models import DeskSettings, Job, Plan
from .remote import issue, recover
from .tests import DRAFT
from .worker import enqueue,run_one


def picture():
    out = io.BytesIO()
    Image.new("RGB",(64,64),"green").save(out,"PNG")
    return SimpleUploadedFile("test.png",out.getvalue(),content_type="image/png")


class TransferTests(TestCase):
    @classmethod
    def setUpClass(cls):
        media=TemporaryDirectory()
        cls.addClassCleanup(media.cleanup)
        cfg=override_settings(MEDIA_ROOT=media.name)
        cfg.enable()
        cls.addClassCleanup(cfg.disable)
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        with override_settings(DEBUG=True):
            call_command("demo_home")
        cls.admin=get_user_model().objects.create_superuser("owner")
        cls.device,cls.token=issue("Mac","worker",cls.admin)
        cls.editor,cls.skill=issue("Chat","skill",cls.admin)
        cls.cfg=DeskSettings.load()
        cls.cfg.codex=cls.cfg.remote=True
        cls.cfg.save()
        cls.plan=Plan.objects.create(title="Статья",focus="каркас",brief="Пример",journal=Journal.objects.get(),
                                     illustration="Сосновый лес")

    def api(self,op,data=None,token=None,files=None,**kwargs):
        payload=json.dumps(data or {})
        args={"data":payload, "content_type":"application/json"} if files is None else {
            "data":{"data":payload,**files}}
        return self.client.post(reverse("editorial_api",args=[op]),secure=True,
            HTTP_AUTHORIZATION="Bearer "+(token or self.token),**args,**kwargs)

    def test_scopes_and_revocation(self):
        self.assertEqual(self.api("status",token="bad").status_code,401)
        self.assertEqual(self.api("claim",token=self.skill).status_code,403)
        self.assertEqual(self.api("submit").status_code,403)
        self.assertEqual(self.api("publish",token=self.skill).status_code,403)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("editorial_devices")),"Mac")
        self.client.post(reverse("editorial_devices"),{"action":"revoke","device":self.device.pk})
        self.assertEqual(self.api("claim").status_code,401)
        with self.assertRaises(Problem):
            Client("http://server.example","fake")

    @patch("editorial.codex.executable",return_value=None)
    def test_no_cli_on_server_and_idempotent_delivery(self, binary):
        job=enqueue("draft",self.admin,self.plan)
        self.assertFalse(run_one())
        task=self.api("claim").json()
        self.assertIn("Пример",task["prompt"])
        self.assertTrue(self.api("claim").json()["busy"])
        self.assertEqual(self.api("heartbeat",task).status_code,200)
        _,token=issue("Second","worker",self.admin)
        self.assertEqual(self.api("complete",task,token).status_code,409)
        task["output"]=DRAFT
        self.assertEqual(self.api("complete",task).json()["state"],"ready")
        self.assertTrue(self.api("complete",task).json()["duplicate"])
        self.assertFalse(binary.called)
        job.refresh_from_db()
        self.assertEqual(job.output["title"],DRAFT["title"])

    def test_lease_expiry(self):
        job=enqueue("draft",self.admin,self.plan)
        first=self.api("claim").json()
        for attempt in (1,2):
            job.lease.until=timezone.now()-timedelta(seconds=5)
            job.lease.save()
            recover(self.cfg)
            self.assertEqual(self.api("complete",first).status_code,409)
            if attempt==1:
                second=self.api("claim").json()
                self.assertNotEqual(first["job"],second["job"])
                job=Job.objects.get(pk=second["job"])
        self.assertFalse(Job.objects.filter(state="queued").exists())

    def test_cover(self):
        enqueue("art",self.admin,self.plan)
        job=self.api("claim").json()
        self.assertEqual(self.api("complete",job,files={"image":SimpleUploadedFile("x.png",b"bad")}).status_code,409)
        self.assertEqual(self.api("complete",job,files={"image":picture()}).json()["state"],"done")
        self.plan.refresh_from_db()
        self.assertTrue(self.plan.cover.file.name.endswith(".webp"))

    def test_forum(self):
        auto=ForumAutomation.load()
        auto.enabled=True
        auto.save()
        agent=Agent.objects.get(mode="start")
        agent.enabled=True
        agent.save()
        run=forum_enqueue(agent,agent.sections.first(),article=Article.objects.first(),user=self.admin)
        task=self.api("claim").json()
        task.update(output={"title":"Окна","body":"Какие окна выбрали?","checks":"","expert":False},
                    usage={"input_tokens":19})
        self.assertEqual(self.api("complete",task).json()["state"],"ready")
        self.assertIsNone(Draft.objects.get(run=run).opened_id)
        run.refresh_from_db()
        self.assertEqual(run.input_tokens,19)

    def test_skill_draft(self):
        body={"idempotency":str(uuid.uuid4()),"output":copy.deepcopy(DRAFT)}
        body["output"]["sections"][0]["picture"]=dict(alt="План",caption="",after=1,prompt="")
        def send():
            return self.api("submit",body,self.skill,{"cover":picture(),"image_0":picture()})
        result=send().json()
        self.assertIn("preview",result)
        self.assertEqual(result,send().json())
        page=Article.objects.get(pk=result["article"])
        self.assertFalse(page.live)
        self.assertEqual(page.content[-1].block_type,"illustration")
        self.assertEqual(self.api("article",{"article":page.pk},self.skill).json()["revision"],page.latest_revision_id)
        self.assertEqual(self.client.get(page.url).status_code,404)

    def test_skill_live_revision(self):
        page=Article.objects.get(slug="budget")
        old=page.title
        body={"idempotency":str(uuid.uuid4()),"output":DRAFT,"article":page.pk,
              "revision":page.latest_revision_id}
        self.assertEqual(self.api("submit",body,self.skill).status_code,200)
        page.refresh_from_db()
        self.assertEqual(page.title,old)
        self.assertEqual(page.get_latest_revision_as_object().title,DRAFT["title"])
        body["idempotency"]=str(uuid.uuid4())
        self.assertEqual(self.api("submit",body,self.skill).status_code,409)
