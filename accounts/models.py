from django.conf import settings
from django.db import models


class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    verified_email = models.EmailField(null=True, unique=True, editable=False)
    avatar = models.ImageField("Аватар", upload_to="avatars/", blank=True)
    name = models.CharField("Отображаемое имя", max_length=50, blank=True)
    bio = models.TextField("О себе", max_length=500, blank=True)
    bookmarks = models.ManyToManyField("forum.Topic", related_name="+", blank=True)
    articles = models.ManyToManyField("home.Article", related_name="+", blank=True)
    subscriptions = models.ManyToManyField("forum.Topic", related_name="subscribers", blank=True)
    helpful = models.ManyToManyField("forum.Post", related_name="likes", blank=True)

    @property
    def is_editorial(self):
        return not self.user.is_active and self.bio == "Редакционная дискуссия"

    def __str__(self):
        return self.name or self.user.username


class Notification(models.Model):
    recipient = models.ForeignKey(Profile, on_delete=models.CASCADE)
    post = models.ForeignKey("forum.Post", on_delete=models.CASCADE)
    read = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["recipient", "post"], name="one_reply_notice")]

    @classmethod
    def visible(cls, user):
        return cls.objects.filter(recipient__user=user, post__approved=True, post__topic__visible=True)


class Registration(models.Model):
    email = models.EmailField(unique=True)
    token_digest = models.CharField(max_length=64, unique=True)
    expires = models.DateTimeField(db_index=True)
