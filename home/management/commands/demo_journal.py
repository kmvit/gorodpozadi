from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from wagtail.images import get_image_model

from home.models import Journal


class Command(BaseCommand):
    help = "Установить рисунок журнала для локальной демонстрации"

    @transaction.atomic
    def handle(self, **options):
        if not settings.DEBUG:
            raise CommandError("Только для локальной разработки.")
        journal = Journal.objects.select_for_update().get()
        if (journal.sketch_id or journal.has_unpublished_changes or journal.locked
                or journal.scheduled_revision or journal.current_workflow_state or not journal.live):
            return
        with (settings.PROJECT_DIR / "static/img/journal.webp").open("rb") as file:
            journal.sketch = get_image_model().objects.create(
                title="Журнал · Эскиз дома и планировка", file=File(file, name="journal.webp"))
        if journal.placeholder == "Например, смета или отопление":
            journal.placeholder = "Смета, котёл…"
        journal.save_revision().publish()
