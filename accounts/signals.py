from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from forum.models import Post
from .models import Notification


@receiver(pre_save, sender=Post)
def check_approval(sender, instance, raw, **kwargs):
    if not raw and instance.approved:
        instance.just_approved = not instance.pk or not Post.objects.filter(
            pk=instance.pk, approved=True).exists()


@receiver(post_save, sender=Post)
def notify_subscribers(sender, instance, raw, **kwargs):
    if raw or not instance.approved or not getattr(instance, "just_approved", False):
        return
    if not instance.topic.visible:
        return
    recipients = instance.topic.subscribers.filter(user__is_active=True).exclude(user_id=instance.author_id)
    Notification.objects.bulk_create(
        [Notification(recipient_id=pk, post=instance) for pk in recipients.values_list("pk", flat=True)],
        ignore_conflicts=True,
    )
