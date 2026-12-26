from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone
from wagtail.contrib.settings.models import BaseGenericSetting, register_setting

from home.models import Article


@register_setting(icon="edit")
class DeskSettings(BaseGenericSetting):
    remote = models.BooleanField("Передавать задания Codex на Mac", default=False,
        help_text="Сервер обслуживает очередь и расписание, подключённый Mac выполняет текст, иллюстрации и задания форума.")
    codex = models.BooleanField("Разрешить задания Codex CLI", default=False)
    model = models.CharField("Модель Codex", blank=True, max_length=80,
                             validators=[RegexValidator(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")],
                             help_text="Пусто — модель CLI по умолчанию")
    style = models.TextField("Редакционные требования", default=(
        "Пиши по-русски для владельца загородного дома. Объясняй конкретные решения простыми словами. "
        "Отделяй пример расчёта от рыночной цены. Не выдумывай личный опыт и источники."))
    codex_limit = models.PositiveSmallIntegerField("Вызовов Codex в сутки", default=6)
    yandex = models.BooleanField("Разрешить платные запросы Яндекс Cloud", default=False)
    yandex_limit = models.PositiveSmallIntegerField("Запросов Яндекс в сутки", default=10)
    region = models.PositiveIntegerField("Регион Яндекса", default=225, validators=[MinValueValidator(1)])
    domain = models.CharField("Домен мониторинга без https://", max_length=200, blank=True,
                              validators=[RegexValidator(r"^[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+$")])
    interval = models.PositiveSmallIntegerField("Дней между замерами, 0 — только вручную", default=0)
    drop = models.PositiveSmallIntegerField("Сигнал при падении на столько позиций", default=5,
                                            validators=[MinValueValidator(1)])
    publish = models.BooleanField("Выпускать одобренные отложенные публикации Wagtail", default=False,
        help_text="Исполняет расписание Wagtail для всего сайта. Не утверждает черновики.")

    class Meta:
        verbose_name = "Настройки редакции"


class Keyword(models.Model):
    phrase = models.CharField("Фраза", max_length=300)
    seed = models.CharField("Исходный запрос", max_length=300)
    region = models.PositiveIntegerField("Регион", default=225)
    volume = models.PositiveBigIntegerField("Частотность", default=0)
    measured = models.DateField("Дата", default=timezone.localdate)
    cluster = models.CharField("Кластер", max_length=300, blank=True, db_index=True)
    manual = models.BooleanField("Сохранить кластер при пересчёте", default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["phrase", "region"], name="editorial_phrase_region")]
        ordering = ["-volume", "phrase"]
        verbose_name = "поисковая фраза"
        verbose_name_plural = "семантика"

    def __str__(self):
        return self.phrase


class Plan(models.Model):
    title = models.CharField("Тема", max_length=200)
    journal = models.ForeignKey("home.Journal", on_delete=models.PROTECT, verbose_name="Журнал")
    section = models.CharField("Раздел", choices=Article.SECTIONS, max_length=12, default="build")
    focus = models.CharField("Основной запрос", max_length=300)
    region = models.PositiveIntegerField("Регион Яндекса", default=225)
    keywords = models.TextField("Дополнительные запросы", blank=True)
    brief = models.TextField("Техническое задание", blank=True)
    sources = models.TextField("Факты, ссылки и редакторские заметки", blank=True,
        help_text="Используйте только открытые материалы. Этот текст передаётся Codex.")
    cover = models.ForeignKey("wagtailimages.Image", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="+", verbose_name="Обложка")
    illustration = models.TextField("Задание на обложку", blank=True)
    target = models.DateField("Плановая дата", blank=True, null=True,
        help_text="Ориентир редакции. Для выпуска установите время публикации в статье и подтвердите в Wagtail.")
    article = models.OneToOneField("home.Article", on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name="Связанная статья", help_text="Выберите для обновления. Иначе будет создан новый черновик.")
    track = models.BooleanField("Проверять позиции по расписанию", default=False)
    revision_needed = models.BooleanField("Требуется пересмотр", default=False)
    notes = models.TextField("Заметки к обновлению", blank=True)
    updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.title

    class Meta:
        verbose_name = "материал"
        verbose_name_plural = "контент-план"
        ordering = [models.F("target").asc(nulls_last=True), "-pk"]


class Job(models.Model):
    KINDS = [("skill", "Черновик из диалога"), ("collect", "Wordstat"), ("draft", "Текст Codex"), ("art", "Обложка Codex"),
             ("rank", "Проверка позиции"), ("forum", "Агенты форума")]
    kind = models.CharField(choices=KINDS, max_length=12)
    plan = models.ForeignKey(Plan, null=True, on_delete=models.CASCADE)
    payload = models.JSONField(default=dict)
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    state = models.CharField(max_length=12, default="queued", db_index=True)
    created = models.DateTimeField(auto_now_add=True)
    started = models.DateTimeField(null=True)
    result = models.TextField(blank=True)
    output = models.JSONField(default=dict)

    class Meta:
        ordering = ["-pk"]
        constraints = [models.UniqueConstraint(fields=["plan", "kind"],
            condition=models.Q(state__in=["queued","running"]), name="editorial_pending")]


class Position(models.Model):
    plan = models.ForeignKey(Plan, related_name="positions", on_delete=models.CASCADE)
    domain = models.CharField(max_length=200)
    phrase = models.CharField(max_length=300)
    region = models.PositiveIntegerField()
    date = models.DateTimeField(default=timezone.now)
    rank = models.PositiveSmallIntegerField(null=True)
    url = models.URLField(max_length=2048, blank=True)
    delta = models.SmallIntegerField(null=True)

    class Meta:
        ordering = ["-date", "-pk"]


class Heartbeat(models.Model):
    seen = models.DateTimeField(auto_now=True)
    message = models.CharField(max_length=200, blank=True)


class InlinePicture(models.Model):
    version = models.ForeignKey(Job, related_name="pictures", on_delete=models.CASCADE)
    section = models.PositiveIntegerField()
    after = models.PositiveIntegerField("После абзаца", default=1)
    image = models.ForeignKey("wagtailimages.Image", verbose_name="Иллюстрация", blank=True,
                              null=True, on_delete=models.SET_NULL, related_name="+")
    alt = models.CharField("Описание изображения (alt)", max_length=250, blank=True)
    caption = models.CharField("Подпись", max_length=500, blank=True)
    credit = models.CharField("Автор или источник", max_length=200, blank=True)
    prompt = models.TextField("Сюжет для Codex", blank=True, max_length=3000)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["version", "section"],name="picture_per_section")]


class Device(models.Model):
    ROLES = [("worker", "Обработчик Codex"), ("skill", "Скилл редактора")]
    name = models.CharField(max_length=80)
    role = models.CharField(choices=ROLES,max_length=10)
    issuer = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE)
    digest = models.CharField(max_length=64,unique=True,editable=False)
    active = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True)
    seen = models.DateTimeField(null=True)
    status = models.CharField(max_length=100,blank=True)

    def __str__(self):
        return self.name


class Lease(models.Model):
    job = models.OneToOneField(Job, related_name="lease", on_delete=models.CASCADE)
    device = models.ForeignKey(Device, on_delete=models.CASCADE)
    key = models.UUIDField(unique=True)
    until = models.DateTimeField(db_index=True)
    attempts = models.PositiveSmallIntegerField(default=1)
    completed = models.BooleanField(default=False)


class Submission(models.Model):
    device = models.ForeignKey(Device,on_delete=models.CASCADE)
    key = models.UUIDField()
    result = models.JSONField()
    digest = models.CharField(max_length=64)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["device","key"],name="unique_editor_upload")]
