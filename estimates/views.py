import json

from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from wagtail.models import Site

from .exports import export
from .models import Estimate, EstimateSettings, GROUPS
from .pricing import calculate, catalog, text


def builder(request, context):
    cfg = EstimateSettings.for_request(request)
    if cfg.title != EstimateSettings._meta.get_field("title").get_default():
        context["tool_title"] = cfg.title
    options = catalog(cfg)
    initial = {key: items[0]["code"] for key, items in options.items()}
    initial.update(area=100, edits={}, extras=[])
    context.update(cfg=cfg, options=options, state=initial, groups=GROUPS,
                   heading=cfg.title, quote=calculate(options, initial))
    return render(request, "estimates/build.html", context)


@require_POST
def process(request, action):
    if action not in ("save","pdf","xlsx"):
        raise Http404
    if action == "save" and not request.user.is_authenticated:
        return JsonResponse({"error":"Войдите в кабинет для сохранения."},status=403)
    cfg = EstimateSettings.for_request(request)
    try:
        payload = json.loads(request.body)
        if not isinstance(payload,dict):
            raise ValueError
        quote = calculate(catalog(cfg),payload.get("state"))
        if payload.get("amounts") != [row["amount"] for row in quote["rows"]]:
            raise ValueError("Расценки изменились. Обновите страницу и проверьте смету.")
        quote["note"] = cfg.note
        name = text(payload.get("name"))
    except (ValueError, RecursionError) as error:
        return JsonResponse({"error":str(error) or "Проверьте данные расчёта."}, status=400)
    if action != "save":
        return export(action, name, quote)
    saved = Estimate.objects.create(site=cfg.site, owner=request.user, name=name, snapshot=quote)
    return JsonResponse({"url":reverse("estimate_detail",args=[saved.pk])})


def personal(request):
    return Estimate.objects.filter(site=Site.find_for_request(request), owner=request.user)


@login_required
def saved(request, pk=None, fmt=None):
    estimates = personal(request)
    if pk:
        item = get_object_or_404(estimates,pk=pk)
        if fmt:
            return export(fmt,item.name,item.snapshot)
        choices = [item]
    else:
        ids = list(dict.fromkeys(request.GET.getlist("id")))
        if not 2 <= len(ids) <= 4 or not all(i.isascii() and i.isdigit() and len(i)<19 for i in ids):
            return render(request,"estimates/saved.html", {"error":"Выберите от двух до четырёх смет."})
        choices = list(estimates.filter(pk__in=ids).order_by("snapshot__total"))
        if len(choices) != len(ids):
            raise Http404
    for item in choices:
        item.difference = item.snapshot["total"] - choices[0].snapshot["total"]
    return render(request,"estimates/saved.html",{"choices":choices})
