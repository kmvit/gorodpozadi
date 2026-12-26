from celery import shared_task

from .worker import run_one, tick


@shared_task(ignore_result=True)
def process_editorial():
    tick()
    run_one()
