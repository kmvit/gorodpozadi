from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from editorial.models import Keyword, Plan
from editorial.semantics import brief
from home.models import Article, Journal


class Command(BaseCommand):
    help = "Добавить шесть стартовых заданий без запуска генерации или публикации"

    @transaction.atomic
    def handle(self, **options):
        if not settings.DEBUG:
            raise CommandError("Только для локального проекта.")
        journal = Journal.objects.get()
        pages = {a.slug:a for a in Article.objects.child_of(journal)}
        topics = [
            ("Сравнение смет на строительство дома", "смета на строительство дома", "budget",
             "Сравнить два предложения до заселения. Учебные данные: первое — 6 млн ₽ и доплаты 800 тыс. ₽, второе — 6,5 млн ₽ и доплаты 100 тыс. ₽. Итоги 6,8 и 6,6 млн ₽. Рассмотреть неясную стоимость фундамента. Не складывать разные предложения в общую смету. Упомянуть калькулятор /tools/compare/."),
            ("Что входит в дом под ключ", "дом под ключ что входит", None,
             "Собрать два обезличенных предложения. Сопоставить этапы и исключения, дать список вопросов подрядчику."),
            ("Подключение электричества на участке", "сколько стоит подключить электричество на участок", None,
             "Запросить действующие условия сетевой компании для выбранного региона. Разделить внешние и внутренние работы."),
            ("Как оценить расходы на отопление", "сколько стоит отопление дома", "boiler",
             "Нужны показания счётчика, площадь, погода и тариф. Объяснить, как отделить бытовую нагрузку. Проверка инженером."),
            ("Как подготовить дачу к зиме", "отопление дачи зимой", "snow",
             "Разобрать режимы редких приездов и ограничения оборудования. Не давать универсальных технических инструкций."),
            ("Почему весной на участке стоит вода", "дренаж участка", "drain",
             "Нужны примеры рельефа и водоотведения. Рассмотреть наблюдения после снеготаяния, проверить с инженером."),
        ]
        for offset, (title, phrase, slug, notes) in enumerate(topics):
            if Plan.objects.filter(journal=journal, focus=phrase).exists():
                continue
            article = pages.get(slug)
            if article and Plan.objects.filter(article=article).exists():
                continue
            anchor = Keyword.objects.filter(phrase=phrase, region=225).first()
            words = Keyword.objects.filter(region=225, cluster=anchor.cluster).exclude(pk=anchor.pk) if anchor else []
            item = Plan(title=title, focus=phrase, journal=journal, article=article,
                        section=article.section if article else "build",
                        keywords="\n".join(k.phrase for k in words[:6]),
                        notes=notes, target=timezone.localdate()+timedelta(days=3+offset*4))
            item.brief = brief(item)
            item.illustration = f"Горизонтальный кадр для журнала «Город позади». {title}. Загородный дом в России, тёплый естественный свет, без надписей."
            item.full_clean()
            item.save()
