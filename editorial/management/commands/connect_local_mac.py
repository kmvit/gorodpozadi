from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from editorial.models import DeskSettings, Job
from editorial.remote import issue
from local_editor.client import HOME, private_write


class Command(BaseCommand):
    help = "Связать локальную демобазу и Mac без вывода ключей в терминал."

    @transaction.atomic
    def handle(self, **options):
        if not settings.DEBUG or settings.DATABASES["default"]["NAME"] != settings.BASE_DIR/"db.sqlite3":
            raise CommandError("Команда только для локальной базы SQLite.")
        if any((HOME/(role+".json")).exists() for role in ("worker","skill")):
            raise CommandError("Подключения уже настроены. Для смены используйте connect.")
        admin=get_user_model().objects.get(username="admin",is_active=True,is_superuser=True)
        cfg=DeskSettings.load()
        if cfg.codex or Job.objects.filter(state__in=["queued","running"]).exists():
            raise CommandError("Перед подключением остановите генерацию и дождитесь завершения заданий.")
        for role,name in (("worker","MacBook · очередь"),("skill","Codex · диалог")):
            device,token=issue(name,role,admin)
            private_write(HOME/(role+".json"),dict(base="http://127.0.0.1:8137",token=token))
        cfg.remote=True
        cfg.save(update_fields=["remote"])
