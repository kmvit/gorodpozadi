from wagtail import blocks
from wagtail.contrib.table_block.blocks import TableBlock
from wagtail.images.blocks import ImageChooserBlock


class Expense(blocks.StructBlock):
    name = blocks.CharBlock(label="Статья расходов")
    amount = blocks.IntegerBlock(label="Сумма в рублях", min_value=0, max_value=999999999999)
    icon = blocks.ChoiceBlock(label="Значок", default="house", choices=[
        ("house", "Дом"), ("water", "Вода"), ("paint", "Отделка"), ("other", "Другое")
    ])


class Budget(blocks.StructBlock):
    title = blocks.CharBlock(label="Подпись к итогу", default="Бюджет до переезда")
    note = blocks.CharBlock(label="Пояснение", required=False)
    image = ImageChooserBlock(label="Иллюстрация", required=False)
    intro = blocks.RichTextBlock(label="Текст перед диаграммой", required=False,
                                 features=["bold", "link", "italic"])
    heading = blocks.CharBlock(label="Заголовок в оглавлении", default="Смета по этапам")
    rows = blocks.ListBlock(Expense(), label="Расходы", min_num=1)

    def get_context(self, value, parent_context=None):
        context = super().get_context(value, parent_context)
        context["total"] = sum(row["amount"] for row in value["rows"])
        return context

    class Meta:
        template = "home/article/budget.html"


class Photo(blocks.StructBlock):
    image = ImageChooserBlock(label="Фотография")
    caption = blocks.CharBlock(label="Подпись", required=False)


class Illustration(Photo):
    alt = blocks.CharBlock(label="Описание для экранных дикторов (alt)", max_length=250,
                           help_text="Опишите, что видно на изображении.")
    credit = blocks.CharBlock(label="Автор или источник", required=False, max_length=200)


class Advice(blocks.StructBlock):
    heading = blocks.CharBlock(label="Заголовок", default="Совет эксперта")
    text = blocks.RichTextBlock(label="Совет", features=["bold", "link", "italic", "ul"])
    author = blocks.CharBlock(label="Имя и специализация")
    photo = ImageChooserBlock(label="Портрет", required=False)


class Content(blocks.StreamBlock):
    heading = blocks.CharBlock(label="Раздел статьи", icon="title")
    text = blocks.RichTextBlock(label="Текст")
    budget = Budget(label="Бюджет и диаграмма")
    illustration = Illustration(label="Иллюстрация в тексте", icon="image")
    gallery = blocks.ListBlock(Photo(), label="Фотогалерея", min_num=1, icon="image")
    table = TableBlock(label="Таблица", icon="table")
    advice = Advice(label="Совет эксперта", icon="user")


def number(label):
    return blocks.DecimalBlock(label=label, min_value=0, max_digits=12, decimal_places=2, required=False)


class Calculators(blocks.StreamBlock):
    house = blocks.StructBlock([
        ("title", blocks.CharBlock(label="Заголовок", default="Калькулятор дома")),
        ("a", number("Площадь, м²")), ("b", number("Цена за м², ₽")), ("c", number("Доплаты, ₽")),
    ], label="Стоимость дома")
    heat = blocks.StructBlock([
        ("title", blocks.CharBlock(label="Заголовок", default="Отопление")),
        ("a", number("Расход, кВт·ч")), ("b", number("Тариф, ₽ за кВт·ч")),
    ], label="Отопление")
    compare = blocks.StructBlock([
        ("title", blocks.CharBlock(label="Заголовок", default="Сравнить сметы")),
        ("a", number("Первая смета")), ("b", number("Доплаты к первой")),
        ("c", number("Вторая смета")), ("d", number("Доплаты ко второй")),
    ], label="Сравнение смет")
