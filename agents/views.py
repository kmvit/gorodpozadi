from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from wagtail.admin.auth import user_passes_test

from editorial.models import DeskSettings, Heartbeat, Job
from editorial.worker import allowed, quota
from home.models import Article
from .models import Agent, Draft, ForumAutomation, Run
from .service import current, eligible_topics, enqueue, inputs, risky, usage


class ReviewForm(forms.Form):
    title = forms.CharField(label="Заголовок", max_length=200, required=False)
    body = forms.CharField(label="Текст", max_length=4500, widget=forms.Textarea(attrs={"rows":7}))
    checked = forms.BooleanField(label="Рекомендации проверены профильным специалистом",required=False)


@transaction.atomic
def handle(request):
    data = request.POST
    action = data.get("action")
    if action=="stop":
        ForumAutomation.objects.filter(pk=ForumAutomation.load().pk).update(enabled=False)
        Job.objects.filter(kind="forum",state__in=["queued","running"]).update(
            state="cancelled",result="Остановлено редактором")
        return "Запуски остановлены. Публикация черновиков заблокирована."
    if action=="cancel":
        Job.objects.filter(kind="forum",state="queued",pk=data["job"]).update(state="cancelled")
        return "Задание снято с очереди."
    if action=="generate":
        agent = get_object_or_404(Agent,pk=data["agent"])
        topic = article = None
        if agent.mode in ("reply","summary"):
            topic = get_object_or_404(eligible_topics(agent),pk=data.get("topic"))
            section = topic.section
        else:
            section = get_object_or_404(agent.sections,pk=data.get("section"))
            if agent.mode=="start":
                article = get_object_or_404(Article.objects.live().public(),pk=data.get("article"))
        enqueue(agent,section,topic=topic,article=article,user=request.user)
        return "Задание добавлено в очередь. После завершения обновите страницу."
    draft = get_object_or_404(Draft.objects.select_for_update(), pk=data["draft"],
                               rejected=False,reviewed__isnull=True,post__isnull=True,run__isnull=False)
    if action=="reject":
        draft.rejected=True
        draft.reviewer=request.user
        draft.reviewed=timezone.now()
        draft.save()
        Job.objects.filter(pk=draft.run.job_id).update(state="discarded",result="Отклонено редактором.")
        return "Черновик отклонён."
    form=ReviewForm(data)
    if not form.is_valid():
        raise ValueError("Проверьте длину заголовка и текста.")
    draft.title=form.cleaned_data["title"]
    draft.body=form.cleaned_data["body"]
    draft.checked=form.cleaned_data["checked"]
    if draft.agent.mode in ("idea","start") and not draft.title:
        raise ValueError("Заполните заголовок.")
    draft.needs_expert = draft.needs_expert or risky(draft.body + " " + draft.title)
    draft.save()
    if action=="save":
        return "Правки сохранены."
    if action!="publish":
        raise ValueError("Недопустимое действие.")
    if not draft.publish(request.user):
        return "Публикация остановлена. Проверьте источник, состояние агента и отметку о проверке специалистом."
    return "Идея добавлена в контент-план." if draft.agent.mode=="idea" else "Опубликовано на форуме."


@user_passes_test(allowed)
def panel(request):
    cfg = ForumAutomation.load()
    desk = DeskSettings.load()
    if request.method=="POST":
        try:
            status = handle(request)
            if status.startswith("Публикация остановлена"):
                messages.warning(request,status)
            else:
                messages.success(request,status)
        except (ValueError,KeyError) as error:
            messages.error(request,str(error))
        return redirect(request.get_full_path())
    tab=request.GET.get("tab","agents")
    runs=Run.objects.select_related("job","agent").order_by("-pk")
    drafts=Draft.objects.filter(run__isnull=False).select_related(
        "agent","topic","run__job","reviewer").order_by("-created")
    waiting=drafts.filter(reviewed__isnull=True,rejected=False)
    context=dict(cfg=cfg,desk=desk,tab=tab,usage=usage(runs,False),
                 remaining=quota(desk,"forum"),count=waiting.count(),
                 pending=runs.filter(job__state__in=["queued","running"]).count(),
                 pulse=Heartbeat.objects.first())
    if tab=="runs":
        context["rows"]=Paginator(runs,30).get_page(request.GET.get("page"))
    elif tab in ("review","history"):
        items=waiting if tab=="review" else drafts.filter(reviewed__isnull=False)
        context["rows"]=Paginator(items,8).get_page(request.GET.get("page"))
        for draft in context["rows"]:
            draft.valid=current(draft.run) if tab=="review" else False
            if draft.valid:
                draft.context_text = inputs(draft.agent,draft.run.job.payload)
            draft.edit=ReviewForm(initial={"title":draft.title,"body":draft.body,"checked":draft.checked},
                                  auto_id=f"draft_{draft.pk}_%s")
    else:
        agents=list(Agent.objects.prefetch_related("sections").order_by("pk"))
        for agent in agents:
            agent.used=usage(agent.run_set.all())["count"]
            if agent.mode in ("reply","summary"):
                topics=eligible_topics(agent)
                if agent.mode=="reply":
                    topics=topics.exclude(posts__approved=True)
                else:
                    topics=topics.filter(posts__approved=True,posts__draft__isnull=True).distinct()
                agent.sources=topics.order_by("-pk")[:150]
        context.update(agents=agents,articles=Article.objects.live().public().filter(
            discussion__isnull=True).order_by("-first_published_at")[:150])
    return render(request,"agents/panel.html",context)
