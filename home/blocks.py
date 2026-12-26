from wagtail.snippets.blocks import SnippetChooserBlock
from estimates.tools import TOOL_CHOICES
from wagtail import blocks
from wagtail.images.blocks import ImageChooserBlock


class Link(blocks.StructBlock):
    label = blocks.CharBlock(label="Подпись", max_length=55)
    page = blocks.PageChooserBlock(label="Страница сайта", required=False)
    address = blocks.CharBlock(label="Или адрес", required=False,
                               help_text="Например, /forum/, /#tools или https://…")

    def clean(self, value):
        value = super().clean(value)
        url = value.get("address", "")
        if bool(value.get("page")) == bool(url):
            raise blocks.StructBlockValidationError(non_block_errors=["Выберите страницу или укажите адрес."])
        if url:
            from django.core.exceptions import ValidationError
            from django.core.validators import URLValidator
            from django.utils.http import url_has_allowed_host_and_scheme

            if not (url.startswith("/") and "\\" not in url and
                    url_has_allowed_host_and_scheme(url, allowed_hosts=set())):
                try:
                    URLValidator(schemes=["https", "http"])(url)
                except ValidationError as error:
                    raise blocks.StructBlockValidationError(block_errors={"address": error})
        return value


class MenuItem(Link):
    children = blocks.ListBlock(Link(), label="Выпадающие ссылки", required=False, default=[])


class FooterColumn(blocks.StructBlock):
    heading = blocks.CharBlock(label="Заголовок")
    links = blocks.ListBlock(Link(), label="Ссылки", min_num=1)


class Selection(blocks.StructBlock):
    heading = blocks.CharBlock(label="Заголовок")
    articles = blocks.ListBlock(blocks.PageChooserBlock(page_type="home.Article"),
                                label="Статьи", min_num=1, max_num=6)


class Seasonal(Selection):
    season = blocks.ChoiceBlock(label="Показывать", choices=[
        ("winter", "Зимой"), ("spring", "Весной"), ("summer", "Летом"), ("autumn", "Осенью")
    ])


class Feature(blocks.StructBlock):
    heading = blocks.CharBlock(label="Заголовок раздела")
    article = blocks.PageChooserBlock(page_type="home.Article", label="История")
    intro = blocks.TextBlock(label="Описание", rows=3)
    badge = blocks.CharBlock(label="Пометка", required=False)
    action = blocks.CharBlock(label="Кнопка", default="Читать историю")


class About(blocks.StructBlock):
    heading = blocks.CharBlock(label="Заголовок")
    text = blocks.RichTextBlock(label="Текст", features=["bold", "link", "italic"])
    image = ImageChooserBlock(label="Иллюстрация", required=False)


class Calculator(blocks.StructBlock):
    tool = blocks.ChoiceBlock(label="Расчёт", choices=TOOL_CHOICES)
    label = blocks.CharBlock(label="Название", max_length=40)


class Stage(blocks.StructBlock):
    name = blocks.CharBlock(label="Этап", max_length=40)
    image = ImageChooserBlock(label="Рисунок")
    tip = blocks.TextBlock(label="Подсказка", rows=3)
    article = blocks.PageChooserBlock(page_type="home.Article", label="Материал", required=False)


class Guide(blocks.StructBlock):
    sketch = ImageChooserBlock(label="Эскиз в шапке", required=False)
    heading = blocks.CharBlock(label="Заголовок этапов", default="Этапы строительства")
    steps = blocks.ListBlock(Stage(), label="Этапы", min_num=1, max_num=6)
    feature = blocks.PageChooserBlock(page_type="home.Article", label="Главный материал", required=False)
    photo = ImageChooserBlock(label="Фото главного материала", required=False)
    label = blocks.CharBlock(label="Метка", default="С чего начать")
    action = blocks.CharBlock(label="Кнопка", default="Читать статью")
    list_title = blocks.CharBlock(label="Заголовок списка", default="Все статьи")
    tools_title = blocks.CharBlock(label="Заголовок инструментов", default="Калькуляторы")
    tools = blocks.ListBlock(Calculator(), label="Калькуляторы", required=False, default=[], max_num=3)
    forum_title = blocks.CharBlock(label="Заголовок обсуждений", default="На форуме")
    threads = blocks.ListBlock(SnippetChooserBlock("forum.Topic"), label="Обсуждения",
                               required=False, default=[], max_num=3)
