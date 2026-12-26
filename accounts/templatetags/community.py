from django import template
from accounts.models import Notification, Profile

register = template.Library()


@register.simple_tag
def unread_count(user):
    return Notification.visible(user).filter(read=False).count()


@register.simple_tag
def has_article(user, page):
    return Profile.objects.filter(user=user, articles=page.pk).exists()
