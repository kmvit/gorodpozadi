from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from wagtail.images import get_image_model

from forum.models import Section, Topic
from home.models import Article, HomePage, Journal

STORIES = [
    ("life", "life", "Жизнь за городом", "Перед переездом попробуйте пожить в выбранном районе неделю. Проверьте дорогу до работы в понедельник утром, доступность доставки вечером и качество связи в дождь."),
    ("drain", "land", "Дренаж участка", "После дождя отметьте на плане участка, где стоит вода и как долго она уходит. Снимки одних и тех же точек в разное время помогут обсудить проблему с инженером."),
    ("boiler", "build", "Как выбрать котёл", "Для разговора с проектировщиком подготовьте план дома, состав стен и перекрытий, размеры окон и режим проживания. Попросите разделить расходы на оборудование, монтаж и обслуживание."),
    ("frame", "build", "Каркасный дом своими руками", "Заведите журнал стройки с фотографиями каждого этапа. Снимайте общий план и крупные детали до закрытия стен, отмечайте дату и привязку к помещению."),
    ("budget", "build", "Что входит в смету", "В каждой строке проверьте объём, единицу измерения, стоимость материалов и работ. Уточните отдельно, кто оплачивает доставку, разгрузку, вывоз отходов и аренду техники."),
    ("land", "land", "Как выбрать участок", "Пройдите от остановки до участка пешком. Посмотрите, как устроен подъезд, куда стекает вода и что видно из будущих окон. Спросите соседей, кто зимой чистит дорогу."),
    ("winter", "life", "Первая зима в доме", "Записывайте показания счётчика в один день недели. Рядом отмечайте погоду и число дней, когда вы были дома. Так проще заметить, как меняется расход в морозы."),
    ("house", "build", "Сколько стоит построить дом 100 м²", "Возьмём учебный пример. При цене 60 000 ₽ за квадратный метр дом площадью 100 м² стоит 6 млн ₽. Если ещё 800 тысяч нужны на подключения и отделку, бюджет до переезда составит 6,8 млн ₽ без участка. Это пример расчёта, а не рыночная оценка.</p><h2>Как сравнить предложения</h2><p>Выпишите всё, что не входит в базовую цену. Если второй подрядчик предлагает 6,5 млн ₽ и доплаты на 100 тысяч, итог при том же объёме работ будет на 200 тысяч меньше. Неизвестные позиции уточните до сравнения."),
]


class Command(BaseCommand):
    help = "Наполнить пустую локальную главную примерами для вёрстки"

    @transaction.atomic
    def handle(self, **options):
        if not settings.DEBUG:
            raise CommandError("Только для локальной разработки")
        home = HomePage.objects.get()
        if home.get_children().exists():
            raise CommandError("У главной уже есть дочерние страницы")
        home.title = "Город позади"
        home.search_description = "Журнал о строительстве дома и жизни за городом. Опыт владельцев, расчёты и форум."
        home.save_revision().publish()
        journal = home.add_child(instance=Journal(title="Журнал", slug="articles"))
        for priority, (slug, section, title, text) in enumerate(STORIES):
            with (settings.PROJECT_DIR / "static/img" / f"{slug}.webp").open("rb") as source:
                cover = get_image_model().objects.create(title=title, file=File(source, name=source.name.split("/")[-1]))
            article = journal.add_child(instance=Article(
                title=title, slug=slug, section=section, priority=priority,
                cover=cover, body=f"<p>{text}</p>"))
            article.save_revision().publish()
        for slug, title in [("land", "Что проверить перед покупкой участка?"),
                            ("systems", "Чем отапливать дом зимой?")]:
            Topic.objects.get_or_create(section=Section.objects.get(slug=slug), title=title,
                                        defaults={"visible": True})

        from django.core.management import call_command
        call_command("demo_sections")
        call_command("demo_journal")
