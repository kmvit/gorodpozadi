import csv
import io
import re
from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Exists, Max, OuterRef, Q, Subquery
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from wagtail.admin.auth import user_passes_test
from wagtail.models import Site

from home.models import Journal
from .articles import apply, audit
from .models import DeskSettings, Device, Heartbeat, Job, Keyword, Plan, Position
from .pictures import PictureForm, prepare
from .models import InlinePicture
from .semantics import brief, cluster, import_csv, make_plan
from .worker import allowed, enqueue, quota, remote_mode


def operate(request, plan, cfg):
    form = request.POST
    action = form.get("action")
    if action == "cancel":
        Job.objects.filter(pk=form.get("job"), state="queued").update(state="cancelled")
        return
    if action == "retry":
        job = get_object_or_404(Job, pk=form.get("job"), state="failed")
        picture = None
        if job.payload.get("picture"):
            picture = get_object_or_404(InlinePicture, pk=job.payload["picture"],version__state="ready")
        enqueue(job.kind, request.user, job.plan, job.payload.get("phrase"), picture=picture)
        return
    if plan:
        if action in ("picture", "draw"):
            with transaction.atomic():
                version = get_object_or_404(Job.objects.select_for_update(), plan=plan, state="ready",
                                            kind="draft", pk=form.get("job"))
                number = int(form["section"])
                if not 0 <= number < len(version.output["sections"]):
                    raise Http404
                instance = version.pictures.filter(section=number).first()
                edit = PictureForm(version, number, instance, data=form)
                if not edit.is_valid():
                    raise ValueError(" ".join(str(error) for errors in edit.errors.values() for error in errors))
                picture = edit.save()
                if action == "draw":
                    enqueue("art", request.user, plan, picture=picture)
            return request.path + f"#section-{version.pk}-{number}"
        if action in ("draft","art","rank"):
            enqueue(action, request.user, plan)
        elif action == "brief":
            if plan.brief.strip():
                raise ValueError("ТЗ уже есть. Отредактируйте его или очистите перед повторной сборкой.")
            plan.brief = brief(plan)
            plan.save()
        elif action == "apply":
            job = get_object_or_404(Job, plan=plan, state="ready", kind="draft", pk=form.get("job"))
            page = apply(job.pk, request.user)
            return reverse("wagtailadmin_pages:edit", args=[page.pk])
        elif action == "discard":
            plan.job_set.filter(pk=form.get("job"), state="ready").update(state="discarded", result="Отклонено")
        else:
            raise Http404
        return
    if action == "cluster":
        cluster(cfg.region)
    elif action == "csv":
        file = request.FILES.get("file")
        if not file or file.size > 4000000:
            raise ValueError("Выберите CSV до 4 МБ.")
        try:
            import_csv(io.StringIO(file.read().decode("utf-8-sig")), cfg.region)
        except (csv.Error, TypeError, KeyError, ValueError, AttributeError):
            raise ValueError("Проверьте кодировку UTF-8, заголовки и формат выгрузки Wordstat.")
    elif action == "collect":
        phrases = list(dict.fromkeys(s.strip() for s in form.get("phrases","").splitlines() if s.strip()))
        if not phrases or len(phrases)>50 or any(len(p)>300 for p in phrases):
            raise ValueError("Укажите 1–50 фраз длиной до 300 символов.")
        with transaction.atomic():
            for phrase in phrases:
                enqueue("collect", request.user, phrase=phrase)
    elif action == "plan":
        keyword = get_object_or_404(Keyword, pk=form.get("keyword"), region=cfg.region)
        journal = Journal.objects.child_of(Site.find_for_request(request).root_page).first()
        if not journal:
            raise ValueError("Создайте журнал под главной страницей.")
        item = make_plan(keyword, journal)
        existing = Plan.objects.filter(journal=journal, focus=item.focus, region=cfg.region).first()
        if existing:
            return reverse("editorial_plan", args=[existing.pk])
        item.full_clean()
        item.save()
        return reverse("editorial_plan", args=[item.pk])
    else:
        raise Http404


@user_passes_test(allowed)
def desk(request, pk=None):
    cfg = DeskSettings.load()
    plan = get_object_or_404(Plan, pk=pk) if pk else None
    if request.method == "POST":
        try:
            destination = operate(request, plan, cfg)
            messages.success(request, "Изменения сохранены.")
            return redirect(destination or request.get_full_path())
        except (ValueError, ValidationError) as exc:
            messages.error(request, str(exc))
            return redirect(request.get_full_path())
    pulse = Heartbeat.objects.first()
    running = Job.objects.filter(state="running").first()
    context = {
        "cfg":cfg, "plan":plan, "pulse":pulse,
        "remote":remote_mode(cfg),
        "mac_online":Device.objects.filter(active=True, role="worker",seen__gte=timezone.now()-timedelta(seconds=100)).exists(),
        "online":bool(pulse and pulse.seen > timezone.now()-timedelta(seconds=90)) or bool(
            running and running.started > timezone.now()-timedelta(minutes=12)),
        "codex_left":quota(cfg, "draft"), "yandex_left":quota(cfg, "collect"),
    }
    if plan:
        page = plan.article.get_latest_revision_as_object() if plan.article_id else None
        context.update(article=page, issues=audit(page,plan.focus) if page else [],
                       versions=[prepare(v) for v in plan.job_set.filter(state="ready")], positions=plan.positions.all()[:30],
                       jobs=plan.job_set.all()[:12])
    else:
        tab = request.GET.get("tab","plan")
        q = request.GET.get("q","").strip()[:150]
        keywords = Keyword.objects.filter(region=cfg.region)
        groups = keywords.values("cluster").annotate(
            size=Count("id"), peak=Max("volume"), key=Max("pk")).order_by("-peak","cluster")
        plans = Plan.objects.select_related("article").annotate(
            has_preview=Exists(Job.objects.filter(plan_id=OuterRef("pk"), state="ready")),
            has_position=Exists(Position.objects.filter(plan_id=OuterRef("pk"))),
            last_rank=Subquery(Position.objects.filter(plan_id=OuterRef("pk")).values("rank")[:1]),
        )
        if tab=="keywords":
            if q:
                groups = groups.filter(cluster__iregex=re.escape(q))
            rows = groups
        elif tab=="queue":
            rows = Job.objects.select_related("plan")
        else:
            if q:
                plans = plans.filter(Q(title__iregex=re.escape(q))|Q(focus__iregex=re.escape(q)))
            rows = plans
        result = Paginator(rows, 20).get_page(request.GET.get("page"))
        if tab=="keywords":
            for group in result:
                group["words"] = keywords.filter(cluster=group["cluster"])[:12]
        context.update(tab=tab, q=q, rows=result, words=keywords.count(), groups=groups.count(),
                       count=Plan.objects.count(), pending=Job.objects.filter(state__in=["running","queued"]).count())
    return render(request,"editorial/desk.html",context)
