from functools import cached_property

from django.db import models
from django.utils import timezone
from wagtail import blocks
from wagtail.admin.panels import FieldPanel, MultiFieldPanel
from wagtail.fields import RichTextField, StreamField
from wagtail.models import Page
from wagtail.search import index
from wagtail.snippets.blocks import SnippetChooserBlock

from forum.models import Topic
from seo.models import PageSEO, SEOSettings
from seo.pagination import first_page_redirect
from .article_blocks import Calculators, Content
from .blocks import About, Calculator, Feature, FooterColumn, Guide, MenuItem, Seasonal, Selection


def current_season():
    return ("winter", "spring", "summer", "autumn")[timezone.localdate().month % 12 // 3]


def public_articles(home):
    return (Article.objects.descendant_of(home).live().public()
            .select_related("cover", "wide_cover").prefetch_related("cover__renditions"))


def selected(queryset, pages):
    ids = list(dict.fromkeys(item.pk for item in pages if item))
    found = queryset.in_bulk(ids)
    return [found[key] for key in ids if key in found]


class HomePage(PageSEO, Page):
    subpage_types = ["home.Journal", "home.TopicsIndex", "home.InfoPage"]
    logo = models.ForeignKey("wagtailimages.Image", verbose_name="Знак рядом с названием",
                             on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    forum_image = models.ForeignKey("wagtailimages.Image", verbose_name="Иллюстрация форума",
                                    on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    forum_picks = StreamField([("topic", SnippetChooserBlock("forum.Topic", label="Тема"))],
                              blank=True, max_num=2, verbose_name="Закреплённые темы",
                              help_text="Оставьте пустым для автоматического выбора двух активных тем.")
    popular_title = models.CharField("Популярное", max_length=60, default="Популярное", blank=True)
    fresh_title = models.CharField("Свежие статьи", max_length=60, default="Свежие статьи", blank=True)
    board_title = models.CharField("Заголовок страницы форума", max_length=100, default="Форум соседей")
    board_intro = models.TextField("Вступление на странице форума", blank=True,
        default="Обсуждаем стройку, делимся сметами и опытом жизни за городом.")
    forum_title = models.CharField("Форум", max_length=60, default="Сейчас на форуме", blank=True)
    forum_action = models.CharField("Кнопка форума", max_length=50, default="Перейти на форум")
    tools_title = models.CharField("Калькуляторы", max_length=60, default="Калькуляторы")
    tools = StreamField([("tool", Calculator(label="Калькулятор"))], blank=True,
                        verbose_name="Ссылки на расчёты", max_num=3)
    navigation = StreamField([("item", MenuItem(label="Пункт меню"))], blank=True,
                             verbose_name="Главное меню")
    sections = StreamField([
        ("topics", blocks.CharBlock(label="Заголовок сетки рубрик", icon="list-ul")),
        ("feature", Feature(label="История строительства")),
        ("seasonal", Seasonal(label="Сезонная подборка")),
        ("selection", Selection(label="Подборка статей")),
        ("about", About(label="О портале")),
    ], blank=True, verbose_name="Блоки под свежими статьями")
    footer = StreamField([("column", FooterColumn(label="Колонка"))], blank=True,
                         verbose_name="Ссылки в подвале")
    tagline = models.CharField("Подпись в подвале", max_length=150, blank=True)
    email = models.EmailField("Почта редакции", blank=True)
    content_panels = Page.content_panels + [
        MultiFieldPanel([FieldPanel(field) for field in (
            "logo", "popular_title", "fresh_title", "forum_title", "forum_image",
            "forum_action", "forum_picks", "tools_title", "tools"
        )], heading="Верх главной", help_text="Очистите заголовок, чтобы скрыть подборку, новые статьи или форум."),
        MultiFieldPanel([FieldPanel("board_title"), FieldPanel("board_intro")], heading="Страница форума"),
        FieldPanel("sections"), FieldPanel("navigation"),
        MultiFieldPanel([FieldPanel(field) for field in ("tagline", "email", "footer")],
                        heading="Подвал сайта"),
    ]

    def featured_topics(self):
        if not self.forum_title:
            return []
        if not self.forum_picks:
            return Topic.public_list()[:2]
        return selected(Topic.public_list(), [block.value for block in self.forum_picks])

    @cached_property
    def categories(self):
        return topic_cards(self)

    def get_context(self, request):
        context = super().get_context(request)
        articles = public_articles(self)
        feed = articles.filter(in_feed=True)
        picks = list(feed.order_by("-priority", "-first_published_at")[:4 if self.popular_title else 1])
        fresh = feed.exclude(pk__in=[p.pk for p in picks]).order_by("-first_published_at")[:4]
        fresh = list(fresh) if self.fresh_title else []
        shown = {article.pk for article in [*picks, *fresh]}
        lower = []
        for block in self.sections:
            data = block.value
            kind = block.block_type
            if kind == "topics":
                items = self.categories
            elif kind == "feature":
                items = selected(articles, [data["article"]])
            elif kind == "about":
                items = bool(data["text"])
            else:
                if kind == "seasonal" and data["season"] != current_season():
                    continue
                items = selected(articles, data["articles"])
            if kind in {"feature", "seasonal", "selection"}:
                items = [article for article in items if article.pk not in shown]
                shown.update(article.pk for article in items)
            if items:
                lower.append({"kind": kind, "data": data, "items": items})
        # Keep the homepage bounded as the journal grows.
        if len(shown) < 15:
            extra = list(articles.exclude(pk__in=shown).order_by("-first_published_at", "-pk")[:15 - len(shown)])
            if extra:
                position = next((i for i, block in enumerate(lower) if block["kind"] == "about"), len(lower))
                lower.insert(position, {"kind": "selection", "data": {"heading": "Ещё в журнале"}, "items": extra})
        context.update(
            lead=picks[0] if picks else None,
            popular=picks[1:],
            fresh=fresh,
            topics=self.featured_topics(),
            lower=lower,
        )
        return context


class TopicsIndex(PageSEO, Page):
    parent_page_types = ["home.HomePage"]
    subpage_types = ["home.TopicPage"]
    max_count_per_parent = 1

    def get_context(self, request):
        context = super().get_context(request)
        context["items"] = topic_cards(self.get_parent())
        return context


class TopicPage(PageSEO, Page):
    parent_page_types = ["home.TopicsIndex"]
    subpage_types = []
    cover = models.ForeignKey("wagtailimages.Image", on_delete=models.PROTECT, related_name="+")
    intro = models.TextField("Введение", blank=True)
    picks = StreamField([("article", blocks.PageChooserBlock(page_type="home.Article", label="Статья"))],
                        verbose_name="Материалы рубрики", blank=True)
    guide = StreamField([("layout", Guide(label="Путеводитель по этапам"))],
                        blank=True, max_num=1, verbose_name="Оформление рубрики")
    content_panels = Page.content_panels + [FieldPanel(name) for name in ("cover", "intro", "picks", "guide")]

    def get_context(self, request):
        context = super().get_context(request)
        articles = public_articles(self.get_parent().get_parent())
        items = selected(articles, [p.value for p in self.picks])
        context["articles"] = items
        if self.guide:
            guide = self.guide[0].value
            targets = [guide.get("feature")] + [step.get("article") for step in guide["steps"]]
            available = {item.pk: item for item in selected(articles, targets)}
            feature = available.get(getattr(guide.get("feature"), "pk", None))
            stages = [(step, available.get(getattr(step.get("article"), "pk", None)))
                      for step in guide["steps"] if step.get("image")]
            order = request.GET.get("order", "new")
            listing = [item for item in items if item != feature]
            if order == "title":
                listing.sort(key=lambda item: item.title.casefold())
            elif order != "editor":
                order = "new"
                listing.sort(key=lambda item: (item.first_published_at or item.latest_revision_created_at, item.pk),
                             reverse=True)
            context.update(guide=guide, stages=stages, feature=feature, listing=listing, order=order,
                           threads=selected(Topic.public_list(), guide.get("threads", [])))
        return context


def topic_cards(home):
    pages = list(TopicPage.objects.descendant_of(home).live().public().select_related("cover").prefetch_related("cover__renditions").order_by("path"))
    ids = {p["value"] for topic in pages for p in topic.picks.raw_data}
    published = set(public_articles(home).filter(pk__in=ids).values_list("pk", flat=True))
    return [topic for topic in pages if any(p["value"] in published for p in topic.picks.raw_data)]


class InfoPage(PageSEO, Page):
    parent_page_types = ["home.HomePage"]
    subpage_types = []
    body = RichTextField("Текст")
    content_panels = Page.content_panels + [FieldPanel("body")]


class Journal(PageSEO, Page):
    parent_page_types = ["home.HomePage"]
    subpage_types = ["home.Article"]
    max_count_per_parent = 1

    intro = models.CharField("Подзаголовок", max_length=200, blank=True,
                             default="О выборе участка, строительстве дома и жизни за городом")
    sketch = models.ForeignKey("wagtailimages.Image", verbose_name="Иллюстрация журнала",
                               null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    placeholder = models.CharField("Подсказка поиска", max_length=100, default="Например, смета или отопление")
    per_page = models.PositiveSmallIntegerField("Статей на странице", default=9,
        choices=[(n, str(n)) for n in (6, 9, 12, 18, 24)])
    show_excerpt = models.BooleanField("Показывать краткое описание", default=True)
    content_panels = Page.content_panels + [
        FieldPanel(key) for key in ("intro", "sketch", "placeholder", "per_page", "show_excerpt")
    ]

    def serve(self, request, *args, **kwargs):
        return first_page_redirect(request) or super().serve(request, *args, **kwargs)

    def get_context(self, request):
        from .journal import journal_context

        context = super().get_context(request)
        context.update(journal_context(self, request))
        return context


class Article(PageSEO, Page):
    parent_page_types = ["home.Journal"]
    subpage_types = []
    SECTIONS = [("build", "Строительство"), ("land", "Участок"), ("life", "Жизнь за городом")]
    section = models.CharField("Раздел", choices=SECTIONS, max_length=12)
    wide_cover = models.ForeignKey("wagtailimages.Image", verbose_name="Обложка для подборок",
                                   on_delete=models.SET_NULL, blank=True, null=True, related_name="+")
    in_feed = models.BooleanField("Показывать в верхних блоках главной", default=True)
    priority = models.PositiveSmallIntegerField("Приоритет на главной", default=0,
        help_text="Первый материал станет обложкой, следующие три попадут в «Популярное».")
    cover = models.ForeignKey("wagtailimages.Image", on_delete=models.PROTECT, related_name="+")
    byline = models.CharField("Автор", max_length=120, default="Редакция «Город позади»")
    avatar = models.ForeignKey("wagtailimages.Image", verbose_name="Фото автора",
                               null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    lead = models.TextField("Вступление", blank=True)
    caption = models.CharField("Подпись обложки", max_length=250, blank=True)
    body = RichTextField("Начало текста", blank=True)
    content = StreamField(Content(), blank=True, verbose_name="Блоки статьи")
    show_toc = models.BooleanField("Показывать оглавление", default=True)
    show_progress = models.BooleanField("Индикатор чтения", default=True)
    calculator = StreamField(Calculators(), blank=True, max_num=1, verbose_name="Калькулятор")
    forum_label = models.CharField("Ссылка на обсуждение", max_length=80, blank=True,
        default="Обсудить на форуме", help_text="В разделе «Темы форума» выберите эту страницу в теме. Очистите надпись, чтобы скрыть ссылку.")
    related_title = models.CharField("Похожие статьи", max_length=80, blank=True, default="Читайте также")
    related = StreamField([("article", blocks.PageChooserBlock(page_type="home.Article", label="Статья"))],
        blank=True, max_num=3, verbose_name="Ручная подборка",
        help_text="Без ручной подборки выводятся материалы из того же раздела. Пустой заголовок скрывает блок.")
    content_panels = Page.content_panels + [
        MultiFieldPanel([FieldPanel(name) for name in ("section", "in_feed", "priority", "wide_cover")],
                        heading="В журнале и на главной"),
        MultiFieldPanel([FieldPanel(name) for name in ("byline", "avatar", "lead", "cover", "caption")],
                        heading="Шапка статьи"),
        FieldPanel("body"), FieldPanel("content"),
        MultiFieldPanel([FieldPanel(name) for name in ("show_toc", "show_progress", "calculator", "forum_label")],
                        heading="Навигация и инструменты"),
        FieldPanel("related_title"), FieldPanel("related"),
    ]
    def journal_text(self):
        parts = [self.title, self.lead, self.search_description, self.byline]
        for name in ("body", "content"):
            parts.extend(self._meta.get_field(name).get_searchable_content(getattr(self, name)))
        return " ".join(parts).casefold().replace("ё", "е")

    search_fields = Page.search_fields + [
        index.SearchField(name) for name in ("lead", "body", "content")
    ] + [index.AutocompleteField("journal_text"), index.FilterField("section"), index.FilterField("priority")]

    def get_context(self, request):
        from .reading import reading_context
        from estimates.models import ToolsSettings
        from estimates.links import related_tools

        context = super().get_context(request)
        context.update(reading_context(self, request))
        cfg = SEOSettings.for_request(request)
        suggestions = []
        if cfg.links:
            context["article_tools"] = related_tools(ToolsSettings.for_request(request), self)
            categories = []
            context["link_categories"] = topic_cards(self.get_parent().get_parent())
            for category in context["link_categories"]:
                ids = [block["value"] for block in category.picks.raw_data]
                if self.pk in ids and not category.noindex and not category.canonical:
                    categories.append(category)
                    suggestions.extend(ids)
            context["categories"] = categories
            if categories:
                context["primary_category"] = next(
                    (item for item in categories if item.slug == self.section), categories[0])
        if self.related_title and (self.related or cfg.links):
            others = Article.objects.child_of(self.get_parent()).live().public().exclude(
                pk=self.pk).select_related("cover", "wide_cover")
            if self.related:
                context["recommendations"] = selected(others, [b.value for b in self.related])
            else:
                others = others.filter(noindex=False, canonical="")
                shared = others.in_bulk(set(suggestions))
                ranked = [shared[key] for key in dict.fromkeys(suggestions) if key in shared]
                remaining = cfg.related_limit - len(ranked)
                if remaining > 0:
                    ranked.extend(others.filter(section=self.section).exclude(
                        pk__in=shared).order_by("-first_published_at", "-pk")[:remaining])
                context["recommendations"] = ranked[:cfg.related_limit]
        if self.forum_label and self.pk:
            context["thread"] = Topic.public_list().filter(page_id=self.pk).first()
        return context
