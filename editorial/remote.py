"""Server-side handoff. No executable, shell arguments or local file names cross the API."""
import hashlib
from django.core.exceptions import ObjectDoesNotExist
import secrets
import uuid
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from . import codex
from .articles import editable, source_text, stamp
from .models import DeskSettings, Device, InlinePicture, Job, Lease, Plan
from .worker import CODEX, allowed, enqueue, quota, remote_mode

TTL = timedelta(minutes=15)


def issue(name, role, issuer):
    if not allowed(issuer) or role not in dict(Device.ROLES) or not 1 <= len(name.strip()) <= 80:
        raise ValueError("Проверьте имя и права подключения.")
    key = secrets.token_urlsafe(40)
    device = Device.objects.create(issuer=issuer, name=name.strip(), role=role,
                                   digest=hashlib.sha256(key.encode()).hexdigest())
    return device, key


def context_for(job, cfg):
    if not cfg.codex or not remote_mode(cfg):
        raise ValueError("Передача Codex на Mac отключена.")
    if job.kind == "forum":
        from agents.service import check_start, forum_prompt
        data = check_start(job)
        run = job.forum_run
        return dict(prompt=forum_prompt(run.agent, data), model=run.model), data
    plan = job.plan
    if not allowed(job.requester) or not editable(plan, job.requester) or stamp(plan) != job.payload["stamp"]:
        raise ValueError("Права, версия материала или ТЗ изменились.")
    if job.kind == "art":
        if job.payload.get("picture"):
            slot = InlinePicture.objects.filter(pk=job.payload["picture"], version__state="ready",
                                                 version__plan=plan).first()
            if not slot or slot.updated.isoformat() != job.payload["changed"]:
                raise ValueError("Описание иллюстрации изменилось.")
            return dict(prompt=slot.prompt, model=cfg.model), slot
        if plan.illustration != job.payload["prompt"]:
            raise ValueError("Описание обложки изменилось.")
        return dict(prompt=plan.illustration, model=cfg.model), None
    page = plan.article.get_latest_revision_as_object() if plan.article_id else None
    return dict(prompt=codex.article_prompt(plan, cfg, source_text(page)),model=cfg.model), None


@transaction.atomic
def claim(device):
    cfg = DeskSettings.objects.select_for_update().get(pk=DeskSettings.load().pk)
    now = timezone.now()
    if not cfg.codex or not remote_mode(cfg):
        return {"paused": True}
    if Lease.objects.filter(device=device,job__state="running",until__gt=now).exists():
        return {"busy": True}
    job = Job.objects.select_for_update().filter(state="queued",kind__in=CODEX).order_by("pk").first()
    if not job:
        return {}
    if quota(cfg, job.kind, pending=False) <= 0:
        return {"paused": True}
    if not Job.objects.filter(pk=job.pk,state="queued").update(state="running",started=now):
        return {}
    job.started, job.state = now, "running"
    try:
        payload, _ = context_for(job,cfg)
    except ValueError as exc:
        job.state, job.result = "failed", str(exc)
        job.save(update_fields=["state","result"])
        return {}
    lease = Lease.objects.create(job=job,device=device,key=uuid.uuid4(),until=now+TTL,
                                 attempts=job.payload.get("attempt",1))
    device.status = f"Задание №{job.pk}"
    device.save(update_fields=["status"])
    return {"job":job.pk,"kind":job.kind,"lease":str(lease.key),**payload}


def owned(device, data):
    try:
        key = uuid.UUID(str(data.get("lease")))
    except ValueError:
        raise ValueError("Неверный идентификатор выдачи.")
    lease = Lease.objects.select_for_update().filter(device=device,key=key,job_id=data.get("job")).first()
    if not lease:
        raise ValueError("Задание не принадлежит устройству.")
    job = Job.objects.select_for_update().get(pk=lease.job_id)
    if not lease.completed and (job.state!="running" or lease.until <= timezone.now()):
        raise ValueError("Задание отменено или истёк срок выдачи.")
    return lease,job


@transaction.atomic
def complete(device, data, upload):
    lease, job = owned(device,data)
    if lease.completed:
        return {"state":job.state,"duplicate":True}
    if data.get("error"):
        job.state="failed"
        job.result="Ошибка на Mac. " + str(data["error"])[:220]
    else:
        cfg = DeskSettings.load()
        if job.plan_id:
            job.plan = Plan.objects.select_for_update().get(pk=job.plan_id)
        _, source = context_for(job,cfg)
        if job.kind=="forum":
            from agents.service import finish
            stats = data.get("usage", {})
            for field in ("input_tokens","output_tokens"):
                value = stats.get(field)
                if type(value) is int and 0 <= value < 2**31:
                    setattr(job.forum_run,field,value)
            job.forum_run.save(update_fields=["input_tokens","output_tokens"])
            job.result = finish(job,source,data.get("output"))
        elif job.kind=="draft":
            job.output=codex.validate(data.get("output"))
            job.state="ready"
            job.result="Текст с Mac готов к проверке."
            Plan.objects.filter(pk=job.plan_id,illustration="").update(illustration=job.output["illustration"])
        else:
            from .transfer import save_image
            if source:
                slot = InlinePicture.objects.select_for_update().get(pk=source.pk)
                if slot.updated != source.updated:
                    raise ValueError("Изменились параметры иллюстрации.")
                slot.image=save_image(upload,slot.alt)
                slot.credit="Иллюстрация создана с помощью ИИ"
                slot.save()
            else:
                job.plan.cover=save_image(upload,job.plan.title)
                job.plan.save(update_fields=["cover"])
            job.state,job.result="done","Изображение с Mac загружено в медиатеку."
    job.save(update_fields=["state","result","output"])
    lease.completed=True
    lease.save(update_fields=["completed"])
    device.status=f"№{job.pk} · {job.state}"
    device.save(update_fields=["status"])
    return {"state":job.state}


@transaction.atomic
def recover(cfg):
    """Retry a lost lease once as a new, separately metered job."""
    expired = Lease.objects.filter(completed=False,job__state="running",until__lte=timezone.now())
    for lease in expired.select_for_update().order_by("pk")[:50]:
        job=lease.job
        if not Job.objects.filter(pk=job.pk,state="running").update(state="failed",result="Связь с Mac потеряна."):
            continue
        if not (cfg.codex and remote_mode(cfg) and lease.attempts < 2 and lease.device.active):
            continue
        try:
            with transaction.atomic():
                context_for(job,cfg)
                if job.kind=="forum":
                    from agents.service import enqueue as forum_enqueue
                    from forum.models import Section, Topic
                    from home.models import Article
                    run = job.forum_run
                    item = forum_enqueue(run.agent, Section.objects.get(pk=job.payload["section"]),
                        article=Article.objects.filter(pk=job.payload["article"]).first(),
                        topic=Topic.objects.filter(pk=job.payload["topic"]).first(),
                        user=job.requester,automatic=run.automatic, retry=True)
                    new = item.job
                else:
                    picture = InlinePicture.objects.filter(pk=job.payload.get("picture")).first()
                    new=enqueue(job.kind,job.requester,job.plan,picture=picture)
                new.payload["attempt"]=lease.attempts+1
                new.save(update_fields=["payload"])
                Job.objects.filter(pk=job.pk).update(result=f"Нет связи с Mac. Повтор №{new.pk}.")
        except (ValueError, ObjectDoesNotExist):
            continue
