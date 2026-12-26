from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from wagtail.images import get_image_model

from home.models import Article, HomePage, InfoPage, Journal, TopicPage, TopicsIndex


def publish(parent, page):
    parent.add_child(instance=page)
    page.save_revision().publish()
    return page


def link(label, target, children=None):
    item = {"label": label}
    if isinstance(target, str):
        item["address"] = target
    else:
        item["page"] = target
    if children is not None:
        item["children"] = children
    return item


def wide_covers(articles):
    for slug in ("land", "budget", "winter", "boiler", "life", "frame"):
        page = articles[slug]
        if page.has_unpublished_changes or page.wide_cover_id:
            continue
        path = settings.PROJECT_DIR / "static/img" / f"wide-{slug}.webp"
        with path.open("rb") as file:
            page.wide_cover = get_image_model().objects.create(
                title=f"Подборка · {page.title}", file=File(file, name=path.name))
        page.save_revision().publish()


class Command(BaseCommand):
    help = "Добавить рубрики и подборки к локальному демо без замены редакторских настроек"

    @transaction.atomic
    def handle(self, **options):
        if not settings.DEBUG:
            raise CommandError("Только для разработки")
        home = HomePage.objects.get()
        if (home.has_unpublished_changes or home.sections or home.navigation or home.footer
                or home.tools or home.tagline or home.email or home.get_children().filter(slug="topics").exists()):
            raise CommandError("Главная уже настроена или имеет черновик")
        journal = Journal.objects.child_of(home).get()
        articles = {a.slug: a for a in Article.objects.child_of(journal).select_related("cover")}
        wide_covers(articles)
        images = {key: a.wide_cover or a.cover for key, a in articles.items()}
        for name, title, section, text in [
            ("project", "Планировка дома для семьи", "build", "Распечатайте план и проведите три маршрута — от машины с покупками до кухни, от спальни до ванной и из сада до места хранения обуви. Где они пересекаются? Хватит ли места с открытыми дверями?"),
            ("systems", "Где разместить коммуникации", "build", "Нанесите на копию плана точки ввода воды, электричества и места обслуживания оборудования. Уточните у проектировщика, где потребуется свободный доступ для замены узлов."),
            ("repair", "С чего начать отделку", "build", "Сделайте пробный выкрас на небольшом участке стены. Оцените цвет утром и вечером при свете тех ламп, которые будут стоять в комнате."),
            ("snow", "Зимние выходные на даче", "life", "Перед поездкой спросите соседей, когда расчистят дорогу. Заранее договоритесь о доставке продуктов и проверьте, где оставить машину на время уборки снега."),
            ("veranda", "Завтрак на веранде", "life", "Поставьте временный стол там, где хотите сделать веранду. Позавтракайте здесь в выходные и посмотрите, когда солнце начинает слепить глаза и удобно ли носить посуду с кухни."),
            ("cottage", "Как уложиться в смету на дом 90 м²", "build", "Учебный пример. При бюджете 6 млн ₽ и цене дома 5,4 млн ₽ на остальные расходы остаётся 600 тысяч. Если подключение коммуникаций обойдётся в 400 тысяч, останется 200 тысяч на отделку и обустройство. До заключения договора стоит уточнить, что именно входит в цену дома."),
        ]:
            path = settings.PROJECT_DIR / "static/img" / f"{name}.webp"
            with path.open("rb") as file:
                images[name] = get_image_model().objects.create(title=title, file=File(file, name=path.name))
            articles[name] = publish(journal, Article(title=title, slug=name, section=section,
                body=f"<p>{text}</p>", cover=images[name], in_feed=False))

        index = publish(home, TopicsIndex(title="Все рубрики", slug="topics"))
        categories = {}
        for slug, title, cover, keys, intro in [
            ("build", "Строительство", "frame", ["frame","house","cottage"], "От первого плана до приёмки дома."),
            ("projects", "Проекты домов", "project", ["project","house"], "Планировки, площадь и повседневные маршруты."),
            ("systems", "Коммуникации", "systems", ["systems","boiler"], "Что обсудить с проектировщиком до отделки."),
            ("heat", "Отопление", "snow", ["boiler","winter"], "Выбор оборудования и учёт расходов зимой."),
            ("land", "Участок", "land", ["land","drain"], "Осмотр земли и благоустройство."),
            ("repair", "Ремонт", "repair", ["repair","budget"], "Материалы, отделка и организация работ."),
            ("budget", "Сметы и цены", "budget", ["budget","house","cottage"], "Что сравнивать в предложениях подрядчиков."),
            ("life", "Жизнь за городом", "veranda", ["life","veranda","snow"], "Привычки, которые меняются после переезда."),
        ]:
            categories[slug] = publish(index, TopicPage(slug=slug, title=title, cover=images[cover],
                intro=intro, picks=[("article", articles[key]) for key in keys]))
        rules = publish(home, InfoPage(title="Правила форума", slug="rules",
            body="<p>Обсуждайте решения и задавайте уточняющие вопросы. Перед публикацией смет скройте адреса, телефоны и подписи. Отделяйте личный опыт от предположений.</p><p>Ответы появляются после проверки редактором.</p>"))

        def links(*keys):
            return [link(categories[key].title, categories[key]) for key in keys]

        tools = [("house","Стоимость дома"), ("heat","Отопление"), ("compare","Сравнение смет")]
        home.tools = [("tool", {"tool": key, "label": title}) for key, title in tools]
        tool_links = [link(title, f"/tools/{key}/") for key, title in tools]
        home.navigation = [("item", item) for item in [
            link("Журнал", journal, [link("Все рубрики", index)] + links("life","budget")),
            link("Строительство", categories["build"], links("projects","systems","heat","repair","budget")),
            link("Участок", categories["land"], [link("Выбор участка", articles["land"]), link("Дренаж", articles["drain"])]),
            link("Форум", "/forum/"),
            link("Калькуляторы", "/tools/", tool_links),
        ]]

        def selection(title, keys, **extra):
            return {"heading": title, "articles": [articles[k] for k in keys], **extra}

        home.sections = [
            ("topics", "Тематические разделы"),
            ("feature", {"heading":"Истории строительства", "article": articles["cottage"],
                "intro":"Считаем, сколько останется на коммуникации и отделку после оплаты коробки.",
                "badge":"Учебный пример", "action":"Разобрать смету"}),
            *[("seasonal", selection(title, keys, season=season)) for season, title, keys in [
                ("winter","Зима за городом",["snow","winter","boiler"]),
                ("spring","Весна на участке",["drain","land","veranda"]),
                ("summer","Летний строительный сезон",["frame","repair","systems"]),
                ("autumn","Готовимся к холодам",["boiler","systems","winter"])
            ]],
            ("selection", selection("Жизнь за городом", ["veranda","life"])),
            ("about", {"heading":"О проекте «Город позади»", "text":
                "<p>Как выбрать участок, сравнить сметы и обустроить дом для жизни круглый год? В журнале разбираем решения по шагам, в калькуляторах считаем расходы, а на форуме обсуждаем опыт владельцев.</p>",
                "image": images["cottage"]}),
        ]
        home.tagline = "Журнал о строительстве и жизни за городом"
        home.footer = [("column", {"heading": title, "links": items}) for title, items in [
            ("Журнал", [link("Все статьи", journal),link("Рубрики", index)] + links("build","land","life")),
            ("Калькуляторы", tool_links),
            ("Сообщество", [link("Форум", "/forum/"),link("Правила форума", rules),link("Поиск по сайту","/search/")]),
        ]]
        home.save_revision().publish()
