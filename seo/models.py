from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator, URLValidator
from django.db import models
from wagtail import blocks
from wagtail.admin.panels import FieldPanel, MultiFieldPanel
from wagtail.contrib.settings.models import BaseSiteSetting, register_setting
from wagtail.fields import StreamField
from wagtail.images.blocks import ImageChooserBlock
from wagtail.models import Page
from estimates.tools import TOOL_CHOICES


def validate_origin(value):
    URLValidator(schemes=["http", "https"])(value)
    parts = urlsplit(value)
    if parts.username is not None or parts.query or parts.fragment or parts.path not in ("", "/"):
        raise ValidationError("Введите адрес сайта без пути, например https://example.ru")


def validate_canonical(value):
    try:
        parts = urlsplit(value)
    except ValueError:
        raise ValidationError("Некорректный адрес.")
    if parts.fragment or parts.username is not None or "\\" in value or any(c.isspace() for c in value):
        raise ValidationError("Уберите пробелы, данные пользователя и якорь из адреса.")
    if value.startswith("/") and not value.startswith("//"):
        return
    URLValidator(schemes=["http", "https"])(value)


def validate_rules(value):
    for line in value.splitlines():
        if line.strip() and not line.strip().startswith("/"):
            raise ValidationError("Укажите по одному пути с / в каждой строке.")


class SocialFields(models.Model):
    canonical = models.CharField("Canonical", max_length=500, blank=True,
        validators=[validate_canonical], help_text="Оставьте пустым для автоматического URL. Для дубля укажите основной адрес.")
    og_title = models.CharField("Заголовок Open Graph", max_length=150, blank=True)
    og_description = models.TextField("Описание Open Graph", blank=True)
    og_image = models.ForeignKey("wagtailimages.Image", verbose_name="Изображение Open Graph",
                                 blank=True, null=True, on_delete=models.SET_NULL, related_name="+")
    in_sitemap = models.BooleanField("Включать в XML-карту сайта", default=True,
        help_text="При условии, что индексация разрешена и это основной адрес.")

    class Meta:
        abstract = True


class PageSEO(SocialFields):
    noindex = models.BooleanField("Закрыть от индексации", default=False)
    promote_panels = Page.promote_panels + [
        MultiFieldPanel([FieldPanel(f) for f in ("noindex", "in_sitemap", "canonical",
                         "og_title", "og_description", "og_image")], heading="SEO и соцсети"),
    ]

    class Meta:
        abstract = True


class ForumSEO(SocialFields):
    seo_title = models.CharField("SEO-заголовок", max_length=150, blank=True)
    search_description = models.TextField("Описание для поиска", blank=True)

    class Meta:
        abstract = True


class Route(blocks.StructBlock):
    path = blocks.ChoiceBlock(label="Страница", choices=[
        ("/forum/", "Форум"), ("/tools/", "Все калькуляторы"),
        *[(f"/tools/{slug}/", label) for slug, label in TOOL_CHOICES]])
    seo_title = blocks.CharBlock(label="Заголовок", required=False)
    search_description = blocks.TextBlock(label="Описание", required=False, rows=2)
    canonical = blocks.CharBlock(label="Canonical", required=False, validators=[validate_canonical])
    og_title = blocks.CharBlock(label="Заголовок Open Graph", required=False)
    og_description = blocks.TextBlock(label="Описание Open Graph", required=False, rows=2)
    og_image = ImageChooserBlock(label="Обложка Open Graph", required=False)
    noindex = blocks.BooleanBlock(label="Закрыть от индексации", required=False)
    in_sitemap = blocks.BooleanBlock(label="Включать в карту сайта", required=False, default=True)


def panel(title, *fields):
    return MultiFieldPanel([FieldPanel(f) for f in fields], heading=title)


@register_setting(icon="site")
class SEOSettings(BaseSiteSetting):
    origin = models.CharField("Основной адрес", max_length=255, blank=True, validators=[validate_origin],
        help_text="Со схемой https://. По умолчанию используется адрес запроса.")
    brand = models.CharField("Название сайта", max_length=100, default="Город позади")
    suffix = models.BooleanField("Добавлять название к заголовкам", default=True)
    description = models.TextField("Запасное описание", blank=True,
        default="Журнал о загородной жизни, строительстве частного дома и обустройстве участка.")
    image = models.ForeignKey("wagtailimages.Image", verbose_name="Общая обложка для соцсетей",
        null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    indexing = models.BooleanField("Разрешить индексацию публичных страниц", default=True)
    sitemap = models.BooleanField("Публиковать sitemap.xml", default=True)
    forum = models.BooleanField("Разрешить индексацию форума", default=True,
        help_text="Темы требуют отдельного одобрения. Скрытые и закрытые темы не индексируются.")
    tools = models.BooleanField("Разрешить индексацию калькуляторов", default=True)
    disallow = models.TextField("Дополнительные запреты обхода robots.txt", blank=True,
        help_text="По одному пути с / в строке. Запрет обхода не заменяет noindex.")
    routes = StreamField([("route", Route(label="Страница"))], blank=True,
        verbose_name="Индивидуальные настройки форума и калькуляторов")
    schema = models.BooleanField("Микроразметка Schema.org", default=True)
    social = models.BooleanField("Open Graph и карточки для соцсетей", default=True)
    links = models.BooleanField("Автоматически подбирать связанные статьи и рубрики", default=True)
    related_limit = models.PositiveSmallIntegerField("Количество автоматических рекомендаций", default=3)
    yandex = models.CharField("Яндекс Вебмастер · код подтверждения", max_length=128, blank=True,
        validators=[RegexValidator(r"^[A-Za-z0-9_-]+$")], help_text="Только значение content из метатега.")
    google = models.CharField("Google Search Console · код подтверждения", max_length=128, blank=True,
        validators=[RegexValidator(r"^[A-Za-z0-9_-]+$")])
    metrica = models.BooleanField("Подключить Яндекс Метрику", default=False)
    counter = models.CharField("Номер счётчика", max_length=12, blank=True,
        validators=[RegexValidator(r"^[1-9][0-9]*$")])
    goals = models.BooleanField("Цели калькуляторов и переходов на форум", default=False)
    panels = [
        panel("Сайт и сниппеты", "origin", "brand", "suffix", "description", "image"),
        panel("Индексация", "indexing", "sitemap", "forum", "tools", "disallow"),
        FieldPanel("routes"),
        panel("Разметка и перелинковка", "schema", "social", "links", "related_limit"),
        panel("Поисковые системы и аналитика", "yandex", "google", "metrica", "counter", "goals"),
    ]

    class Meta:
        verbose_name = "SEO и аналитика"

    def clean(self):
        super().clean()
        if self.metrica and not self.counter:
            raise ValidationError({"counter": "Введите номер счётчика или отключите Метрику."})
        if self.related_limit > 6:
            raise ValidationError({"related_limit": "Максимум 6 похожих статей."})
        paths = [b.value["path"] for b in self.routes]
        if len(set(paths)) != len(paths):
            raise ValidationError("Для каждого адреса задайте только один набор настроек.")
