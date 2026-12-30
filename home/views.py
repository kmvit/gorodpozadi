from estimates.guides import GUIDES
from estimates.models import ToolsSettings
from estimates.tools import CATALOG, ToolForm, compute, comparison_rows
from wagtail.models import Site
from .models import public_articles, selected
from django import forms
from django.http import Http404
from django.shortcuts import render


class Calculator(forms.Form):
    def __init__(self, labels, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for key, label in zip("abcd", labels):
            self.fields[key] = forms.DecimalField(label=label, min_value=0,
                                                  max_digits=12, decimal_places=2)


TOOLS = {
    "house": ("Стоимость дома", ["Площадь, м²", "Цена за м², ₽", "Доплаты, ₽"]),
    "heat": ("Отопление", ["Расход на отопление за месяц, кВт·ч", "Единый тариф, ₽ за кВт·ч"]),
    "compare": ("Сравнение смет", ["Первая смета, ₽", "Доплаты к первой, ₽",
                                    "Вторая смета, ₽", "Доплаты ко второй, ₽"]),
}


def tools(request):
    cfg = ToolsSettings.for_request(request)
    return render(request, "estimates/directory.html", {
        "directory": cfg, "heading": cfg.title, "tool_description": cfg.intro,
        "tool_art": "img/guides/budget/0.webp",
    })


def calculator(request, slug):
    if slug not in CATALOG:
        raise Http404
    cfg = ToolsSettings.for_request(request)
    card = next(block.value for block in cfg.tools if block.block_type == slug)
    articles = public_articles(Site.find_for_request(request).root_page)
    if card.get("related"):
        related = selected(articles, card["related"])
    else:
        keys = CATALOG[slug].articles
        found = {p.slug:p for p in articles.filter(slug__in=keys)}
        related = [found[k] for k in keys if k in found]
    guide = GUIDES[slug]
    tool = CATALOG[slug]
    context = {
        "guide": guide,
        "tool_title": guide.title if card["title"] == tool.title else card["title"],
        "card": card, "tool_slug": slug, "heading": card["title"], "directory_title": cfg.title,
        "tool_description": guide.description if card["intro"] == tool.description else card["intro"],
        "tool_image": card.get("image"), "related": related,
        "tool_art": "estimates/house.webp" if slug=="house" else f"estimates/tools/{slug}.webp",
        "note": cfg.note,
    }
    if slug == "house":
        from estimates.views import builder
        form = Calculator(TOOLS[slug][1], request.GET or None)
        context.update(form=form, results=calculate(form, slug))
        return builder(request, context)

    data = request.POST if request.method=="POST" else request.GET
    bound = request.method=="POST" or any(k in data for k in ToolForm(slug).fields)
    if bound and request.method=="GET" and slug=="heat" and "a" in data:
        data = data.copy()
        data.setdefault("other","0")
        data.setdefault("months","1")
    form = ToolForm(slug, data=data if bound else None, defaults=card)
    demo = ToolForm(slug, data={**dict(card), "kind":"slab"})
    if slug == "compare":
        context["compare_rows"] = list(comparison_rows(form))
        context["parameters"] = [form[key] for key in ("a","b","c","d","unknown_a","unknown_b")]
    else:
        context["parameters"] = form
    active = form if bound else demo
    rows, results = [], {}
    if active.is_valid():
        rows = compute(slug, active.cleaned_data)
        if bound:
            results = {name: value for name,value,unit in rows}
            if slug=="heat":
                results["Итого"] = rows[1][1]
        if slug=="compare":
            a,b = rows[0][1], rows[1][1]
            uncertain = active.cleaned_data["unknown_a"] or active.cleaned_data["unknown_b"]
            if uncertain:
                context["verdict"] = "Показаны только известные суммы. Уточните стоимость неоценённых работ перед выбором."
            elif a==b:
                context["verdict"] = "Суммы предложений равны."
            else:
                context["verdict"] = "При одинаковом составе работ дешевле предложение " + ("А." if a<b else "Б.")
    context.update(form=form, rows=rows, results=results)
    return render(request, "home/tool.html", context)


def calculate(form, slug):
    results = {}
    if form.is_valid():
        values = form.cleaned_data
        a, b = values["a"], values["b"]
        if slug == "compare":
            first, second = a + b, values["c"] + values["d"]
            results = {"Первая": first, "Вторая": second, "Разница": abs(first - second)}
        else:
            results = {"Итого": a * b + values.get("c", 0)}
    return results
