from django.conf import settings
from django.db import models
from django.utils import timezone


from seo.models import ForumSEO


class Section(ForumSEO):
    noindex = models.BooleanField("Закрыть раздел от индексации", default=False)
    title = models.CharField("Раздел", max_length=120)
    slug = models.SlugField(unique=True)
    description = models.TextField("Описание", blank=True)

    def __str__(self):
        return self.title


class Topic(ForumSEO):
    seo_approved = models.BooleanField("Одобрено для индексации", default=False)
    @classmethod
    def public_list(cls):
        approved = models.Q(posts__approved=True)
        return cls.objects.select_related("section").filter(visible=True).annotate(
            replies=models.Count("posts", filter=approved),
            last_reply=models.Max("posts__created", filter=approved),
        ).order_by(models.F("last_reply").desc(nulls_last=True), "-pk")

    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                               null=True, blank=True, editable=False)
    body = models.TextField("Подробности вопроса", blank=True)
    created = models.DateTimeField("Создана", default=timezone.now, editable=False)
    section = models.ForeignKey(Section, on_delete=models.PROTECT)
    title = models.CharField("Заголовок", max_length=220)
    page = models.OneToOneField("wagtailcore.Page", on_delete=models.SET_NULL,
                                blank=True, null=True, related_name="discussion")
    visible = models.BooleanField("Показывать на форуме", default=False)
    closed = models.BooleanField("Закрыта для ответов", default=False)

    def __str__(self):
        return self.title


class Post(models.Model):
    topic = models.ForeignKey(Topic, on_delete=models.CASCADE, related_name="posts")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    body = models.TextField("Сообщение")
    quote = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, editable=False)
    approved = models.BooleanField("Одобрено", default=False)
    created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.body[:70]
