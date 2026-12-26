from django.db.models.signals import post_save
from django.dispatch import receiver

from editorial.models import Job
from .models import Agent, ForumAutomation


@receiver(post_save, sender=Agent)
@receiver(post_save, sender=ForumAutomation)
def cancel_disabled(sender, instance, raw, **kwargs):
    if raw or instance.enabled:
        return
    jobs = Job.objects.filter(kind="forum",state__in=["queued","running"])
    if sender is Agent:
        jobs = jobs.filter(forum_run__agent=instance)
    jobs.update(state="cancelled",result="Отключено в настройках форума.")
