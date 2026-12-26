from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from wagtail.images import get_image_model

from forum.models import Section, Topic
from home.models import Article
from .demo_home import STORIES


class Command(BaseCommand):
    help = "Оформить исходную демонстрационную статью о доме 100 м²"

    @transaction.atomic
    def handle(self, **options):
        if not settings.DEBUG:
            raise CommandError("Только для разработки")
        pages = {a.slug: a for a in Article.objects.select_related("cover", "wide_cover")}
        page = pages["house"]
        original = next(row[-1] for row in STORIES if row[0] == "house")
        if (page.has_unpublished_changes or page.content or page.lead or page.calculator
                or page.body != f"<p>{original}</p>" or not page.live):
            raise CommandError("Статья уже отредактирована")
        path = settings.PROJECT_DIR / "static/img/cutaway.webp"
        with path.open("rb") as file:
            image = get_image_model().objects.create(title="Дом в разрезе", file=File(file, name=path.name))
        page.lead = "Разбираем смету по этапам и считаем, сколько денег понадобится до переезда."
        page.search_description = page.lead
        page.body = ""
        page.calculator = [("house", {"title":"Калькулятор дома", "a":100, "b":60000, "c":800000})]
        page.content = [
            ("budget", {"title":"Бюджет до переезда", "note":"Пример расчёта без стоимости участка",
                        "image": image, "intro":"<p>При цене 60 000 ₽ за квадратный метр сам дом стоит 6 млн ₽. Ещё 800 тысяч заложим на подключения и отделку. Это учебная смета, а не средняя цена строительства.</p>",
                        "heading":"Смета по этапам", "rows":[
                            {"name":"Дом", "amount":6000000, "icon":"house"},
                            {"name":"Подключения", "amount":300000, "icon":"water"},
                            {"name":"Отделка", "amount":500000, "icon":"paint"},
                        ]}),
            ("heading", "Коммуникации"),
            ("text", "<p>В нашем примере участок уже куплен. На подключение электричества, воду и канализацию мы отвели 300 000 ₽. Чтобы заменить эту условную сумму своей, попросите подрядчика обозначить на плане, где заканчивается оплаченная часть работ.</p><p>Если в договоре указано «до границы участка», отдельно уточните стоимость трассы до дома, земляных работ и восстановления дорожек.</p>"),
            ("gallery", [{"image": pages["systems"].cover, "caption":"Узлы ввода и разводка труб"},
                         {"image": pages["boiler"].wide_cover, "caption":"Оборудование котельной"}]),
            ("heading", "Отделка"),
            ("text", "<p>На отделку в примере осталось 500 000 ₽. Начните со списка работ по комнатам. Для ванной отдельно укажите подготовку стен, плитку, сантехнику и монтаж. Так легче увидеть, что включено в стоимость и что придётся докупить.</p>"),
            ("illustration", {"image":pages["repair"].cover, "alt":"Комната с деревянной обшивкой, стремянкой и банкой краски",
                              "caption":"Для каждой комнаты запишите отдельно стоимость материалов, подготовки поверхностей и работы мастера."}),
            ("advice", {"heading":"Совет по смете", "text":"<p>Если цена работы пока неизвестна, оставьте пометку «уточнить». Ноль в этой строке создаст впечатление, что работа уже оплачена.</p>", "author":"Редакция «Город позади»"}),
            ("heading", "Как сравнить предложения"),
            ("text", "<p>Второй подрядчик предлагает дом за 6,5 млн ₽ и доплаты на 100 тысяч. Если состав работ одинаковый, итоговая стоимость окажется на 200 тысяч ниже.</p>"),
            ("illustration", {"image":pages["project"].cover, "alt":"План помещений и деревянный макет дома на столе",
                              "caption":"Дайте подрядчикам одну версию проекта. Тогда можно сравнить объёмы работ по каждой комнате."}),
            ("table", {"table_header_choice":"row", "first_row_is_table_header":True,
                       "data":[["Статья","Подрядчик А","Подрядчик Б"],["Дом","6 000 000 ₽","6 500 000 ₽"],
                               ["Доплаты","800 000 ₽","100 000 ₽"],["Всего","6 800 000 ₽","6 600 000 ₽"]]}),
            ("text", '<p>Проверьте, что оба предложения включают одни и те же материалы, доставку и монтаж. Свою пару предложений можно проверить в <a href="/tools/compare/">калькуляторе сравнения смет</a>.</p>'),
        ]
        page.related = [("article", pages[k]) for k in ("project","frame","budget")]
        page.save_revision().publish()
        Topic.objects.get_or_create(page=page, defaults={
            "title": "Что включить в смету на дом 100 м²?", "visible": True,
            "section": Section.objects.get(slug="costs")})
