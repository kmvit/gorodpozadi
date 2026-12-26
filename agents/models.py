from datetime import time

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models, transaction
from django.utils import timezone
from wagtail.contrib.settings.models import BaseGenericSetting, register_setting


@register_setting(icon="comment")
class ForumAutomation(BaseGenericSetting):
    enabled = models.BooleanField("Разрешить агентов форума", default=False,
        help_text="Для генерации также нужен Codex в настройках редакции. Все результаты требуют проверки.")
    daily_limit = models.PositiveSmallIntegerField("Вызовов на весь форум в сутки", default=3)
    daily_budget = models.PositiveIntegerField("Плановый бюджет в сутки, ₽", default=0,
        help_text="0 — ограничивать только число запусков. При заданном бюджете укажите оценку стоимости вызова для каждого агента.")
    wait_hours = models.PositiveSmallIntegerField("Сколько часов ждать ответ читателя", default=12)
    summary_after = models.PositiveSmallIntegerField("Новых ответов для сводки", default=10,
                                                     validators=[MinValueValidator(1)])
    class Meta:
        verbose_name = "Автоматизация форума"


class Agent(models.Model):
    MODES = [("start","Обсуждение статьи"), ("reply","Ответ на вопрос"),
             ("summary","Итоги обсуждения"), ("idea","Идея для журнала")]
    name = models.CharField("Роль", max_length=80, unique=True)
    enabled = models.BooleanField("Включён", default=False)
    mode = models.CharField("Задача", max_length=10, choices=MODES, default="reply")
    sections = models.ManyToManyField("forum.Section", verbose_name="Разделы")
    instruction = models.TextField("Инструкция")
    model = models.CharField("Модель Codex", blank=True, max_length=80,
        validators=[RegexValidator(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")], help_text="Пусто — как в редакции.")
    automatic = models.BooleanField("Запускать по расписанию", default=False)
    start = models.TimeField("С",default=time(9))
    end = models.TimeField("До",default=time(19), help_text="По Москве. Одинаковое время — круглосуточно.")
    interval = models.PositiveIntegerField("Минимальный интервал, минут",default=180,
                                            validators=[MinValueValidator(1)])
    limit = models.PositiveSmallIntegerField("Лимит вызовов в сутки", default=1)
    cost = models.PositiveIntegerField("Плановая стоимость одного вызова, ₽",default=0)

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = "агент форума"
        verbose_name_plural = "агенты форума"


class Run(models.Model):
    job = models.OneToOneField("editorial.Job",on_delete=models.CASCADE,related_name="forum_run")
    agent = models.ForeignKey(Agent,on_delete=models.PROTECT)
    event = models.CharField(max_length=150,db_index=True)
    model = models.CharField(max_length=80,blank=True)
    cost = models.PositiveIntegerField(default=0)
    input_tokens = models.PositiveIntegerField(null=True)
    output_tokens = models.PositiveIntegerField(null=True)
    automatic = models.BooleanField(default=False)


class Draft(models.Model):
    agent = models.ForeignKey(Agent, on_delete=models.PROTECT)
    run = models.OneToOneField(Run, null=True, blank=True, on_delete=models.PROTECT,editable=False)
    topic = models.ForeignKey("forum.Topic", on_delete=models.CASCADE, null=True, blank=True)
    event_key = models.CharField(max_length=150)
    title = models.CharField("Заголовок",max_length=200,blank=True)
    body = models.TextField("Черновик")
    created = models.DateTimeField(auto_now_add=True)
    rejected = models.BooleanField("Отклонён", default=False)
    post = models.OneToOneField("forum.Post", null=True, blank=True,
                                on_delete=models.PROTECT, editable=False)
    opened = models.OneToOneField("forum.Topic",null=True,blank=True,on_delete=models.PROTECT,
                                  related_name="agent_origin",editable=False)
    plan = models.ForeignKey("editorial.Plan",null=True,blank=True,on_delete=models.PROTECT,editable=False)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,editable=False)
    reviewed = models.DateTimeField(null=True, editable=False)
    needs_expert = models.BooleanField(default=False,editable=False)
    checked = models.BooleanField(default=False,editable=False)
    checks = models.TextField(blank=True,editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["agent", "topic", "event_key"],
                                    name="one_draft_per_event")
        ]

    @transaction.atomic
    def publish(self, editor):
        from forum.models import Topic
        from .service import current, make_plan, risky

        draft = Draft.objects.select_for_update().get(pk=self.pk)
        mode = draft.run.job.payload["mode"] if draft.run_id else "reply"
        permission = {"start":"forum.add_topic","idea":"editorial.add_plan"}.get(mode,"forum.add_post")
        if not editor.has_perms(["agents.change_draft", permission]):
            raise PermissionDenied
        if draft.reviewed or draft.rejected or draft.post_id:
            return draft.post or draft.opened or draft.plan
        agent = Agent.objects.select_for_update().get(pk=draft.agent_id)
        if not agent.enabled or not draft.body.strip():
            return None
        topic = Topic.objects.select_for_update().filter(pk=draft.topic_id).first()
        if draft.run_id:
            if not ForumAutomation.load().enabled or not current(draft.run):
                return None
            if (draft.needs_expert or risky(draft.body)) and not draft.checked:
                return None
        if mode == "start":
            source = draft.run.job.payload
            if not draft.title.strip() or Topic.objects.filter(page_id=source["article"]).exists():
                return None
            draft.opened = Topic.objects.create(page_id=source["article"],section_id=source["section"],
                title=draft.title,body=f"ИИ · {agent.name}\n\n{draft.body}",visible=True)
        elif mode == "idea":
            draft.plan = make_plan(draft)
        else:
            if (not topic or topic.closed or not topic.visible or
                    not agent.sections.filter(pk=topic.section_id).exists()):
                return None
            draft.post = topic.posts.create(author=editor, approved=True,
                                            body=f"ИИ · {agent.name}\n\n{draft.body}")
        draft.reviewer = editor
        draft.reviewed = timezone.now()
        draft.save()
        if draft.run_id:
            from editorial.models import Job
            Job.objects.filter(pk=draft.run.job_id).update(state="done",result=(
                "Идея добавлена в план." if draft.plan_id else "Опубликовано после проверки."))
        return draft.post or draft.opened or draft.plan
