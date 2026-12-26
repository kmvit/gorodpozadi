from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from wagtail.images import get_image_model

from forum.models import Topic
from home.models import Article, TopicPage


def drawing(key, title):
    path = settings.PROJECT_DIR / "static/img/build" / f"{key}.webp"
    with path.open("rb") as file:
        return get_image_model().objects.create(title=title, file=File(file, name=path.name))


class Command(BaseCommand):
    help = "Добавить путеводитель в локальную демонстрационную рубрику «Строительство»"

    @transaction.atomic
    def handle(self, **options):
        page = TopicPage.objects.get(slug="build")
        if (not settings.DEBUG or page.guide or page.has_unpublished_changes or page.locked
                or page.scheduled_revision or not page.live):
            raise CommandError("Доступно только для исходной локальной рубрики без черновиков.")
        articles = {a.slug:a for a in Article.objects.live().public().filter(section="build")}
        stages = [
            ("project", "Проект", "Сверьте план с тем, как семья пользуется комнатами. Проверьте места для хранения и открывания дверей.", "project"),
            ("base", "Фундамент", "Уточните, какие данные об участке понадобились проектировщику. Сравните, включены ли земляные работы и доставка в предложение подрядчика.", "budget"),
            ("wall", "Стены", "Запросите у подрядчика полный состав стены и уточните, что будет закрыто обшивкой. Запланируйте фотографии скрытых работ.", "frame"),
            ("roof", "Кровля", "При сравнении предложений проверьте, указаны ли водостоки, примыкания и доставка вместе с покрытием.", "budget"),
            ("warm", "Утепление", "Попросите проектировщика объяснить расчёт теплопотерь для стен, окон и перекрытий. Он пригодится и при выборе отопления.", "boiler"),
            ("finish", "Отделка", "Составьте перечень работ по комнатам и сделайте пробные выкрасы до закупки материалов.", "repair"),
        ]
        page.intro = "От выбора проекта до готового дома"
        page.picks = [("article", articles[k]) for k in ("frame","project","budget","house","repair","systems","boiler","cottage")]
        page.guide = [("layout", {
            "sketch":drawing("sketch","Эскиз загородного дома"),
            "heading":"Этапы строительства",
            "steps":[{"name":title,"tip":tip,"image":drawing(key,title),"article":articles[slug]}
                     for key,title,tip,slug in stages],
            "feature":articles["house"], "photo":drawing("timber","Дом на этапе строительства"),
            "label":"С чего начать", "action":"Читать статью", "list_title":"Все статьи",
            "tools_title":"Калькуляторы","tools":[{"tool":"house","label":"Стоимость дома"},
                                                   {"tool":"compare","label":"Сравнение смет"},
                                                   {"tool":"blocks","label":"Газобетонные блоки"}],
            "forum_title":"На форуме",
            "threads":list(Topic.objects.filter(visible=True, section__slug="costs")[:1]),
        })]
        page.guide.stream_block.clean(page.guide)
        page.save_revision().publish()
