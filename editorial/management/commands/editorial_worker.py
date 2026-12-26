import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections
from editorial.worker import run_one, tick


class Command(BaseCommand):
    help = "Фоновый обработчик редакции, один экземпляр на базу данных"

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")

    def handle(self, **options):
        scheduled = 0
        while True:
            close_old_connections()
            try:
                if time.monotonic() >= scheduled:
                    tick()
                    scheduled = time.monotonic() + 30
                busy = run_one()
            except Exception as exc:
                if options["once"]:
                    raise
                self.stderr.write(f"Ошибка рабочего процесса: {type(exc).__name__}")
                busy = False
            if options["once"]:
                return
            if not busy:
                time.sleep(4)
