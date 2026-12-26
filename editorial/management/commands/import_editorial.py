from django.conf import settings
from django.core.management.base import BaseCommand
from editorial.semantics import import_csv


class Command(BaseCommand):
    help = "Загрузить сохранённую российскую выборку Wordstat"

    def handle(self, **options):
        with (settings.BASE_DIR / "research/wordstat.csv").open(encoding="utf-8-sig") as file:
            self.stdout.write(str(import_csv(file, 225)))
