from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from wagtail import blocks
from wagtail.contrib.settings.models import BaseSiteSetting, register_setting
from wagtail.fields import StreamField
from wagtail.images.blocks import ImageChooserBlock


from .tools import CATALOG, ToolForm


GROUPS = {
    "base": "Фундамент", "wall": "Стены и перекрытия", "roof": "Кровля",
    "facade": "Окна и фасад", "services": "Коммуникации", "finish": "Отделка",
}


class Choice(blocks.StructBlock):
    code = blocks.CharBlock(label="Код", max_length=32, help_text="Короткий постоянный идентификатор варианта")
    name = blocks.CharBlock(label="Название", max_length=50)


class Rate(Choice):
    group = blocks.ChoiceBlock(label="Раздел сметы", choices=list(GROUPS.items()))
    price = blocks.IntegerBlock(label="Рублей за м² общей площади дома", min_value=0, max_value=1000000)
    image = ImageChooserBlock(label="Иллюстрация", required=False)


class Factor(Choice):
    factor = blocks.DecimalBlock(label="Коэффициент", decimal_places=3, min_value=0.01, max_value=10)


def defaults():
    rows = [
        ("base", "plate", "Плита", 9000), ("base", "strip", "Ленточный", 7500),
        ("base", "pile", "Свайный", 5500),
        ("wall", "frame", "Каркас", 25000), ("wall", "blocks", "Газобетон", 29000),
        ("wall", "wood", "Брус", 31000),
        ("roof", "metal", "Металлочерепица", 11000), ("roof", "soft", "Гибкая черепица", 12500),
        ("roof", "seam", "Фальцевая кровля", 14000),
        ("facade", "basic", "Стандарт", 15000), ("facade", "plus", "Улучшенные", 19500),
        ("services", "standard", "Базовые", 3000), ("services", "extended", "Расширенные", 6000),
        ("services", "off", "Не учитывать", 0),
        ("finish", "full", "Чистовая", 5000), ("finish", "rough", "Черновая", 2500),
        ("finish", "off", "Без отделки", 0),
    ]
    data = [("rate", dict(group=g, code=c, name=n, price=p)) for g,c,n,p in rows]
    for code,name,factor in [("mo","Московская область",1),("lo","Ленинградская область",0.98),
                             ("south","Краснодарский край",0.92),("other","Другой регион",1)]:
        data.append(("region",dict(code=code,name=name,factor=str(factor))))
    data.extend([("floor",dict(code="one",name="1 этаж",factor="1")),
                 ("floor",dict(code="two",name="2 этажа",factor="0.95"))])
    return data


@register_setting(icon="home")
class EstimateSettings(BaseSiteSetting):
    title = models.CharField("Заголовок",max_length=120,default="Калькулятор стоимости дома")
    note = models.CharField("Примечание",max_length=220,
        default="Учебный пример без стоимости участка. Цены и коэффициенты условные.")
    drawing = models.ForeignKey("wagtailimages.Image",verbose_name="Дом в разрезе", related_name="+",
                                null=True, blank=True,on_delete=models.SET_NULL)
    overview = models.ForeignKey("wagtailimages.Image",verbose_name="Дом в сводке", related_name="+",
                                 null=True, blank=True,on_delete=models.SET_NULL)
    catalog = StreamField([("region",Factor(label="Регион")), ("floor",Factor(label="Этажность")),
                           ("rate",Rate(label="Материал или работа"))],
                          verbose_name="Расценки и коэффициенты",default=defaults,
                          help_text="Первый вариант каждой группы выбран изначально. Этажность влияет на первые четыре раздела. Регион влияет на все шесть.")

    def clean(self):
        super().clean()
        seen = set()
        for row in self.catalog:
            group = row.value.get("group",row.block_type)
            key = (group,row.value["code"])
            if key in seen:
                raise ValidationError(f"Код «{key[1]}» повторяется в одной группе.")
            seen.add(key)
        if set(GROUPS).union({"region","floor"}) - {key[0] for key in seen}:
            raise ValidationError("Нужны регион, этажность и хотя бы одна расценка для каждого из шести разделов.")

    class Meta:
        verbose_name = "Калькулятор дома"


class Estimate(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,related_name="estimates")
    site = models.ForeignKey("wagtailcore.Site",on_delete=models.CASCADE)
    name = models.CharField(max_length=80)
    created = models.DateTimeField(auto_now_add=True)
    snapshot = models.JSONField()

    class Meta:
        ordering = ["-created","-pk"]





def card(slug, tool):
    fields = [
        ("title", blocks.CharBlock(label="Название", max_length=90, default=tool.title)),
        ("intro", blocks.TextBlock(label="Описание", default=tool.description, rows=2)),
        ("image", ImageChooserBlock(label="Иллюстрация", required=False)),
        ("related", blocks.ListBlock(blocks.PageChooserBlock(page_type="home.Article"),
            label="Статьи вместо автоматической подборки", required=False, default=[], max_num=3)),
    ]
    if slug != "house":
        fields += [("method", blocks.TextBlock(label="Как считаем", default=tool.method))]
        for name, field in ToolForm(slug).fields.items():
            if field.initial is None:
                continue
            cls = blocks.DecimalBlock if hasattr(field, "decimal_places") else blocks.IntegerBlock
            props = {"decimal_places":3} if cls == blocks.DecimalBlock else {}
            fields.append((name, cls(label=field.label, default=str(field.initial),
                                    min_value=field.min_value, max_value=field.max_value, **props)))
    return blocks.StructBlock(fields, label=tool.title)


def cards():
    return [(slug, dict(title=tool.title, intro=tool.description, related=[], **({"method":tool.method} if tool.method else {}),
                        **{field[0]:str(field[2]) for field in tool.fields}))
            for slug, tool in CATALOG.items()]


@register_setting(icon="list-ul")
class ToolsSettings(BaseSiteSetting):
    title = models.CharField("Название раздела", default="Калькуляторы", max_length=100)
    intro = models.TextField("Подзаголовок", default="От первой сметы до расходов на жизнь в доме")
    note = models.CharField("Примечание", default="Значения приведены для примера. Укажите свои размеры и цены.",max_length=240)
    tools = StreamField([(slug,card(slug,tool)) for slug,tool in CATALOG.items()], default=cards,
                        verbose_name="Порядок, оформление и начальные значения",
                        help_text="По одному блоку каждого типа. Настройки дома и цены конструкций находятся в разделе «Калькулятор дома».")

    def clean(self):
        super().clean()
        keys = [block.block_type for block in self.tools]
        if len(keys)!=len(CATALOG) or set(keys)!=set(CATALOG):
            raise ValidationError("Оставьте по одному блоку каждого калькулятора.")
        for row in self.tools:
            if row.block_type == "house":
                continue
            values = dict(row.value)
            if row.block_type == "concrete":
                values["kind"] = "slab"
            form = ToolForm(row.block_type, data=values)
            if not form.is_valid():
                raise ValidationError(f'{row.value["title"]} — проверьте начальные значения. {form.errors.as_text()}')

    class Meta:
        verbose_name = "Раздел калькуляторов"
