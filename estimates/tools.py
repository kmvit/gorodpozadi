"""Public tool definitions. All dimension fields are user-supplied, not design recommendations."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING

from django import forms


@dataclass(frozen=True)
class Tool:
    title: str
    description: str
    method: str
    articles: tuple
    fields: tuple = ()


# Field tuples: key, label, example, optional minimum and maximum.
RESERVE = ("reserve", "Запас, %", 5, 0, 100)
OPEN = ("openings", "Площадь проёмов, м²", 14, 0)
CATALOG = {
    "house": Tool("Стоимость дома", "Выберите конструкцию дома и получите подробную смету с разбивкой по этапам.",
                  "", ("house", "cottage", "project")),
    "compare": Tool("Сравнение смет", "Сравните два предложения с учётом доплат и проверьте, все ли расходы известны.",
        "К базовой цене каждого предложения прибавляем доплаты. Если есть неоценённые работы, итог — нижняя граница. Сравнивайте одинаковые объёмы работ.",
        ("budget", "house", "cottage"), (
            ("a","Смета А, ₽",6000000,0), ("b","Доплаты А, ₽",800000,0),
            ("c","Смета Б, ₽",6500000,0), ("d","Доплаты Б, ₽",100000,0))),
    "heat": Tool("Стоимость отопления", "Посчитайте расходы на электрическое отопление за месяц и за сезон.",
        "Из показаний за месяц вычитаем бытовой расход. Остаток умножаем на единый тариф и число месяцев. Для сезонной оценки используйте средний месяц, без разбивки по тарифным зонам.",
        ("boiler","winter","snow"), (
            ("a","Общий расход за месяц, кВт·ч",2200,0), ("b","Тариф, ₽ за кВт·ч",6,0),
            ("other","Из них на бытовые нужды, кВт·ч",200,0), ("months","Месяцев в сезоне",7,1,12))),
    "blocks": Tool("Газобетонные блоки", "Узнайте количество блоков и объём кладки с вычетом окон и дверей.",
        "Площадь прямоугольных стен без проёмов делим на площадь лицевой стороны блока. Учитываем запас, округляем вверх до целого блока. Один слой кладки, без швов, перемычек и фронтонов.",
        ("frame","budget","house"), (
            ("length","Суммарная длина стен, м",40), ("height","Высота стен, м",3), OPEN,
            ("block","Длина блока, мм",600), ("rise","Высота блока, мм",250),
            ("depth","Толщина блока, мм",300), RESERVE, ("price","Цена за м³, ₽",6500,0))),
    "concrete": Tool("Бетон для фундамента", "Определите объём бетона для плиты или ленты по размерам проекта.",
        "Перемножаем три размера и добавляем запас. Для ленты берите общую длину непересекающихся участков одного сечения. Арматура и опалубка в цену не входят. Размеры задаются по проекту, несущую способность калькулятор не проверяет.",
        ("house","land","budget"), (
            ("length","Длина, м",10), ("width","Ширина, м",10), ("height","Толщина или высота, м",0.3),
            RESERVE, ("price","Цена за м³, ₽",7000,0))),
    "fence": Tool("Забор", "Рассчитайте число пролётов, опор и стоимость ограждения.",
        "Длину одного прямого участка делим на максимальную ширину пролёта и округляем вверх. Опор на одну больше, чем пролётов. Считайте каждую прямую без ворот отдельно. Общие угловые опоры учитывайте один раз.",
        ("land","drain","budget"), (
            ("length","Длина прямого участка, м",30), ("span","Максимальная ширина пролёта, м",2.5),
            ("panel","Цена секции, ₽",3500,0), ("post","Цена опоры, ₽",1200,0), ("install","Монтаж за весь участок, ₽",0,0))),
    "roof": Tool("Кровля", "Оцените площадь скатов, число листов покрытия и стоимость материала.",
        "Для каждого одинакового прямоугольного ската отдельно округляем число листов по длине и ширине. Размеры ската берите по наклонной со свесами, а листа — с учётом нахлёстов. Не учитываем коньки и другие доборные элементы.",
        ("frame","budget","house"), (
            ("planes","Одинаковых скатов",2,1,20), ("length","Длина карниза, м",11),
            ("slope","Длина по скату, м",6), ("width","Полезная ширина листа, м",1.1),
            ("sheet","Полезная длина листа, м",3), RESERVE, ("price","Цена листа, ₽",2400,0))),
    "insulation": Tool("Утеплитель", "Переведите площадь и проектную толщину утепления в число упаковок.",
        "Делим проектную толщину на толщину плиты и округляем число слоёв вверх. Из площади вычитаем проёмы, добавляем запас, затем округляем до упаковки. Теплотехнический расчёт толщины не выполняется.",
        ("winter","boiler","frame"), (
            ("area","Площадь с проёмами, м²",120), OPEN, ("depth","Толщина по проекту, мм",150),
            ("layer","Толщина плиты, мм",50), ("pack","Площадь плит в упаковке, м²",6),
            RESERVE, ("price","Цена упаковки, ₽",1800,0))),
    "lumber": Tool("Пиломатериалы", "Узнайте объём партии досок или бруса в кубометрах и цену покупки.",
        "Ширину и толщину переводим из миллиметров в метры. Объём одной доски умножаем на число штук с запасом. Для заготовок разных размеров проведите отдельные расчёты.",
        ("frame","repair","budget"), (
            ("length","Длина доски, м",6), ("width","Ширина, мм",150), ("depth","Толщина, мм",50),
            ("pieces","Количество досок, шт.",40,1,1000000), RESERVE, ("price","Цена за м³, ₽",22000,0))),
    "upkeep": Tool("Содержание дома", "Сведите регулярные платежи и сезонные расходы в бюджет на год.",
        "Складываем ежемесячные платежи за 12 месяцев и добавляем годовые расходы. Если отопление уже включает электричество, не учитывайте его второй раз. Среднее за месяц не отражает зимний пик.",
        ("life","winter","snow"), (
            ("power","Электричество без отопления, ₽/мес.",1500,0), ("water","Вода и канализация, ₽/мес.",800,0),
            ("regular","Интернет, вывоз мусора и взносы, ₽/мес.",2000,0),
            ("heat","Отопление, ₽/год",84000,0), ("repair","Ремонт и обслуживание, ₽/год",30000,0),
            ("tax","Налоги и страхование, ₽/год",12000,0))),
}

TOOL_CHOICES = [(key, spec.title) for key, spec in CATALOG.items()]


class ToolForm(forms.Form):
    def __init__(self, slug, data=None, defaults=None):
        super().__init__(data=data)
        self.slug = slug
        defaults = defaults or {}
        if slug == "concrete":
            self.fields["kind"] = forms.ChoiceField(label="Форма", choices=[("slab","Плита"),("strip","Лента")])
        for key, label, example, *limits in CATALOG[slug].fields:
            minimum = limits[0] if limits else Decimal("0.001")
            maximum = limits[1] if len(limits)>1 else (1000000000 if minimum==0 else 10000)
            field = forms.IntegerField if key in ("months","pieces","planes") else forms.DecimalField
            params = {} if field is forms.IntegerField else {"max_digits":14,"decimal_places":3}
            self.fields[key] = field(label=label, initial=defaults.get(key, example),
                                     min_value=minimum, max_value=maximum, **params)
        if slug == "compare":
            comparison_fields(self)
            for variant in ("А","Б"):
                self.fields["unknown_" + ("a" if variant=="А" else "b")] = forms.BooleanField(
                    label=f"В смете {variant} есть работы без цены", required=False)

    def clean(self):
        v = super().clean()
        if self.errors:
            return v
        if self.slug == "compare":
            add_supplements(self, v)
        if self.slug in ("blocks","insulation"):
            full = v["area"] if self.slug=="insulation" else v["length"]*v["height"]
            if v["openings"]>=full:
                self.add_error("openings","Проёмы должны занимать меньше общей площади.")
        if self.slug=="heat" and v["other"]>v["a"]:
            self.add_error("other","Бытовой расход превышает общий.")
        return v


def ceil(value):
    return int(value.to_integral_value(rounding=ROUND_CEILING))


def compute(key, v):
    reserve = 1 + v.get("reserve", Decimal(0))/100
    if key=="compare":
        a,b = v["a"]+v["b"],v["c"]+v["d"]
        return [("Смета А",a,"₽"), ("Смета Б",b,"₽"), ("Разница",abs(a-b),"₽")]
    if key=="heat":
        usage = v["a"]-v["other"]
        monthly = usage*v["b"]
        return [("На отопление",usage,"кВт·ч"),("За месяц",monthly,"₽"),("За сезон",monthly*v["months"],"₽")]
    if key=="blocks":
        area = v["length"]*v["height"]-v["openings"]
        count = ceil(area*1000000*reserve/(v["block"]*v["rise"]))
        volume = count*v["block"]*v["rise"]*v["depth"]/1000000000
        rows = [("Площадь кладки",area,"м²"),("Блоки с запасом",count,"шт."),("К закупке",volume,"м³")]
        cost = volume*v["price"]
    elif key=="concrete":
        volume = v["length"]*v["width"]*v["height"]
        rows = [("Объём по проекту",volume,"м³"),("С запасом",volume*reserve,"м³")]
        cost = volume*reserve*v["price"]
    elif key=="fence":
        spans = ceil(v["length"]/v["span"])
        rows = [("Секции",spans,"шт."),("Опоры",spans+1,"шт.")]
        cost = spans*v["panel"]+(spans+1)*v["post"]+v["install"]
    elif key=="roof":
        area = v["planes"]*v["length"]*v["slope"]
        count = ceil(v["length"]/v["width"])*ceil(v["slope"]/v["sheet"])*v["planes"]
        rows = [("Площадь скатов",area,"м²"),("Без запаса",count,"шт."),("Листы с запасом",ceil(count*reserve),"шт.")]
        cost = ceil(count*reserve)*v["price"]
    elif key=="insulation":
        layers = ceil(v["depth"]/v["layer"])
        area = (v["area"]-v["openings"])*layers*reserve
        packs = ceil(area/v["pack"])
        rows = [("Слоёв",layers,""),("Площадь плит",area,"м²"),("Упаковки",packs,"шт.")]
        cost = packs*v["price"]
    elif key=="lumber":
        volume = v["length"]*v["width"]*v["depth"]/1000000
        count = ceil(v["pieces"]*reserve)
        rows = [("Одна доска",volume,"м³"),("С запасом",count,"шт."),("Общий объём",volume*count,"м³")]
        cost = volume*count*v["price"]
    elif key=="upkeep":
        monthly = v["power"]+v["water"]+v["regular"]
        yearly = monthly*12+v["heat"]+v["repair"]+v["tax"]
        return [("Регулярные платежи",monthly,"₽/мес."),("В среднем за месяц",yearly/12,"₽"),("За год",yearly,"₽")]
    else:
        raise ValueError("Неизвестный расчёт")
    return [*rows,("Стоимость",cost,"₽")]


LINE_CHOICES = [
    ("included","Включено"), ("extra","Доплата"), ("unknown","Цена неизвестна"), ("skip","Не требуется"),
]
LINE_ITEMS = ("Фундамент", "Окна и двери", "Инженерные сети", "Отделка", "Доставка", "Монтаж")


def comparison_fields(form):
    for index, label in enumerate(LINE_ITEMS):
        for side in ("a", "b"):
            prefix = f"{side}{index}"
            form.fields[prefix] = forms.ChoiceField(label=label, choices=LINE_CHOICES, required=False)
            form.fields[prefix+"_price"] = forms.DecimalField(
                label="Доплата, ₽", min_value=0, max_value=1000000000, decimal_places=2, required=False)


def comparison_rows(form):
    for index, label in enumerate(LINE_ITEMS):
        yield label, [(form[f"{side}{index}"],form[f"{side}{index}_price"]) for side in ("a","b")]


def add_supplements(form, data):
    for side, amount in (("a","b"),("b","d")):
        for i in range(len(LINE_ITEMS)):
            field = f"{side}{i}"
            if data[field] == "unknown":
                data["unknown_"+side] = True
            elif data[field] == "extra":
                extra = data[field+"_price"]
                if extra is None:
                    form.add_error(field+"_price", "Укажите доплату.")
                else:
                    data[amount] += extra
