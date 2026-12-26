from datetime import timedelta

from django.conf import settings
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.utils import timezone

from . import codex, yandex
from .articles import editable, source_text, stamp
from .models import DeskSettings, Heartbeat, InlinePicture, Job, Plan

CODEX = ("draft", "art", "forum")
YANDEX = ("collect", "rank")


def allowed(user):
    return bool(user and user.is_active and user.is_superuser)


def remote_mode(cfg):
    return cfg.remote or getattr(settings, "EDITORIAL_REMOTE_ONLY", False)


def check(kind, cfg):
    if kind in CODEX:
        if not cfg.codex:
            raise ValueError("Codex выключен в настройках редакции.")
        if not remote_mode(cfg) and not codex.executable():
            raise ValueError("Рабочий процесс не видит codex.")
    elif kind in YANDEX:
        if not cfg.yandex:
            raise ValueError("Платные запросы Яндекса выключены.")
        if kind == "rank" and not cfg.domain:
            raise ValueError("Сначала укажите домен мониторинга.")
    else:
        raise ValueError("Неизвестный тип задания.")


def quota(cfg, kind, pending=True):
    types, limit = (CODEX, cfg.codex_limit) if kind in CODEX else (YANDEX, cfg.yandex_limit)
    jobs = Job.objects.filter(kind__in=types)
    used = jobs.filter(started__date=timezone.localdate()).count()
    return limit - used - (jobs.filter(state="queued").count() if pending else 0)


@transaction.atomic
def enqueue(kind, user=None, plan=None, phrase=None, picture=None):
    cfg = DeskSettings.objects.select_for_update().get(pk=DeskSettings.load().pk)
    check(kind, cfg)
    if quota(cfg, kind) <= 0:
        raise ValueError("Суточный лимит исчерпан с учётом очереди.")
    if not allowed(user) and not (kind=="rank" and user is None and plan.track):
        raise ValueError("Нет доступа к редакции.")
    if kind == "forum":
        raise ValueError("Используйте панель агентов форума.")
    if plan and kind in CODEX and not editable(plan, user):
        raise ValueError("Нет прав на материал.")
    if kind=="draft" and not plan.brief.strip():
        raise ValueError("Сначала подготовьте техническое задание.")
    if kind=="art" and picture is None and not plan.illustration.strip():
        raise ValueError("Заполните задание на обложку в плане.")
    payload = {"region":cfg.region,"phrase":phrase} if kind=="collect" else {"stamp":stamp(plan)}
    if kind=="art":
        if picture:
            if not picture.prompt.strip() or not picture.alt.strip():
                raise ValueError("Для генерации укажите сюжет и alt.")
            if picture.version.plan_id != plan.pk or picture.version.state != "ready":
                raise ValueError("Версия больше не доступна для иллюстрирования.")
            payload.update(picture=picture.pk, changed=picture.updated.isoformat())
        else:
            payload["prompt"] = plan.illustration
    if kind=="rank":
        payload["domain"] = cfg.domain
    try:
        return Job.objects.create(kind=kind, plan=plan, payload=payload, requester=user)
    except IntegrityError:
        raise ValueError("Это задание уже в очереди.")


def monitor(cfg):
    if not cfg.interval or not cfg.domain or not cfg.yandex:
        return
    since = timezone.now() - timedelta(days=cfg.interval)
    for plan in Plan.objects.filter(track=True, article__live=True).select_related("article"):
        if quota(cfg,"rank") <= 0:
            break
        if plan.positions.filter(domain=cfg.domain.lower(), phrase=plan.focus, region=plan.region,
                                 date__gte=since).exists():
            continue
        if plan.job_set.filter(kind="rank", created__date=timezone.localdate()).exists():
            continue
        enqueue("rank", plan=plan)


def execute(job, cfg):
    check(job.kind, cfg)
    if job.kind == "forum":
        if remote_mode(cfg):
            raise ValueError("Генерация перенесена на Mac.")
        from agents.service import execute as execute_forum
        return execute_forum(job)
    plan = job.plan
    if job.requester_id and not allowed(job.requester):
        raise ValueError("Права инициатора изменились.")
    if job.kind == "collect":
        if not job.requester_id:
            raise ValueError("Нет инициатора.")
        return yandex.collect(**job.payload)
    if stamp(plan) != job.payload["stamp"]:
        raise ValueError("Данные плана изменились. Повторите запуск.")
    if job.kind == "rank":
        if cfg.domain != job.payload["domain"] or not (job.requester_id or plan.track):
            raise ValueError("Проверьте домен и настройки мониторинга.")
        return yandex.rank(plan, cfg)
    if remote_mode(cfg):
        raise ValueError("Генерация перенесена на Mac.")
    if not allowed(job.requester) or not editable(plan, job.requester):
        raise ValueError("Недостаточно прав.")
    if job.kind == "art":
        if job.payload.get("picture"):
            slot = InlinePicture.objects.get(pk=job.payload["picture"],version__state="ready",version__plan=plan)
            if slot.updated.isoformat() != job.payload["changed"]:
                raise ValueError("Сюжет изменился. Повторите запуск.")
            image = codex.illustrate(plan,cfg,scene=slot.prompt,title=slot.alt)
            attached = InlinePicture.objects.filter(pk=slot.pk,updated=slot.updated,version__state="ready").update(
                image=image,credit="Иллюстрация создана с помощью ИИ",updated=timezone.now())
            if not attached:
                return f"Изображение №{image.pk} сохранено в библиотеке. Черновик изменился."
            return f"Иллюстрация №{image.pk} добавлена в раздел {slot.section + 1}."
        if plan.illustration != job.payload["prompt"]:
            raise ValueError("Задание на обложку изменилось.")
        image = codex.illustrate(plan,cfg)
        if not Plan.objects.filter(pk=plan.pk, updated=plan.updated).update(cover=image):
            return f"Изображение №{image.pk} в библиотеке. План изменился, выберите обложку вручную."
        return f"Обложка №{image.pk} добавлена в план."
    previous = plan.article.get_latest_revision_as_object() if plan.article_id else None
    job.output = codex.write(plan, cfg, source_text(previous))
    Plan.objects.filter(pk=plan.pk, illustration="", updated=plan.updated).update(
        illustration=job.output["illustration"])
    job.state = "ready"
    return "Проверьте текст и сохраните черновик."


def run_one():
    with transaction.atomic():
        cfg = DeskSettings.objects.select_for_update().get(pk=DeskSettings.load().pk)
        pending = Job.objects.filter(state="queued")
        if remote_mode(cfg):
            pending = pending.exclude(kind__in=CODEX)
        job = pending.order_by("pk").first()
        if not job:
            return False
        if quota(cfg, job.kind, pending=False) <= 0:
            Job.objects.filter(pk=job.pk).update(state="failed", result="Лимит уменьшен. Повторите вручную.")
            return True
        if not Job.objects.filter(pk=job.pk, state="queued").update(state="running", started=timezone.now()):
            return False
    job.state = "done"
    try:
        job.result = execute(job, cfg)
    except Exception as error:
        job.state = "failed"
        job.result = str(error)[:250] if type(error) is ValueError else f"Ошибка {type(error).__name__}. Проверьте конфигурацию и ответ сервиса."
    Job.objects.filter(pk=job.pk, state="running").update(
        state=job.state, result=job.result, output=job.output)
    return True


def tick():
    cfg = DeskSettings.load()
    from .remote import recover
    recover(cfg)
    Job.objects.filter(state="running", lease__isnull=True, started__lt=timezone.now()-timedelta(minutes=15)).update(
        state="failed", result="Время выполнения истекло. Автоповтор отключён.")
    if cfg.publish:
        call_command("publish_scheduled", verbosity=0)
    monitor(cfg)
    from agents.service import schedule
    schedule(cfg)
    Heartbeat.objects.update_or_create(pk=1, defaults={"message":"Работает"})
