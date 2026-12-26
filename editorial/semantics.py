import csv
import re
from collections import defaultdict
from datetime import date

from django.db import transaction

from .models import Keyword, Plan

STOP = set("и в по с из на для у что сколько где зачем как какой какая какие можно ли надо лучше стоит стоить это при под от до за или руб цена цены".split())


def tokens(text):
    return {word[:5] for word in re.findall(r"[а-яa-z0-9]+", text.lower().replace("ё", "е"))
            if len(word) >= 3 and word not in STOP and not word.isdigit()}


@transaction.atomic
def cluster(region):
    rows = list(Keyword.objects.filter(region=region))
    # Inverted index of anchor phrases. Do not combine counts of overlapping requests.
    anchors = {}
    lookup = defaultdict(set)
    changed = []
    for row in rows:
        words = tokens(row.phrase)
        seed = tokens(row.seed)
        best = row.seed
        if row.manual:
            best = row.cluster or row.seed
        elif words:
            candidates = set().union(*(lookup[t] for t in words))
            quality = 0.60
            for key in sorted(candidates):
                basis = anchors[key]
                if len(words & basis) < 2:
                    continue
                score = len(words & basis) / len(words | basis)
                if score > quality:
                    best, quality = key, score
            if quality == 0.60 and len(words - seed) >= 2 and row.volume >= 100:
                best = row.phrase
        if best not in anchors:
            anchors[best] = tokens(best)
            for word in anchors[best]:
                lookup[word].add(best)
        if row.cluster != best:
            row.cluster = best
            changed.append(row)
    Keyword.objects.bulk_update(changed, ["cluster"], batch_size=200)
    return len(anchors)


@transaction.atomic
def store(rows, region):
    unique = {}
    for phrase, seed, count, measured in rows:
        name = " ".join(phrase.lower().split())
        if not name or not seed.strip() or len(name) > 300 or len(seed) > 300 or not 0 <= int(count) <= 10**12:
            raise ValueError("Проверьте фразы и частотности")
        unique[name] = (seed.strip(), int(count), measured)
    known = {row.phrase: row for row in Keyword.objects.filter(region=region, phrase__in=unique)}
    new, changed = [], []
    for name, (seed, count, measured) in unique.items():
        row = known.get(name)
        if row and row.measured > measured:
            continue
        if row:
            changed.append(row)
        else:
            row = Keyword(phrase=name, region=region)
            new.append(row)
        row.seed, row.volume, row.measured = seed, count, measured
    Keyword.objects.bulk_create(new, batch_size=200)
    Keyword.objects.bulk_update(changed, ["seed", "volume", "measured"], batch_size=200)
    cluster(region)
    return len(new) + len(changed)


def import_csv(stream, region):
    reader = csv.DictReader(stream, delimiter=";")
    rows = []
    for line in reader:
        if len(rows) >= 5000:
            raise ValueError("Не более 5000 фраз за раз")
        rows.append((line["Вариант"], line["Исходная фраза"], int(line["Запросы"]),
                     date.fromisoformat(line["Дата выгрузки"])))
    if not rows:
        raise ValueError("Нет фраз")
    return store(rows, region)


def brief(plan):
    queries = [q.strip() for q in plan.keywords.splitlines() if q.strip()]
    return "\n".join([
        f"Тема — {plan.title}", f"Основной запрос — {plan.focus}. Регион Яндекса — {plan.region}.",
        "В начале дайте короткий ответ и укажите, от каких исходных условий он зависит.",
        "Задачи читателя для разделов статьи:",
        *[f"• {q}" for q in (queries[:8] or [plan.focus])],
        "Разберите конкретный пример. Для цен укажите источник, дату, регион и состав работ.",
        "Для числовой разбивки приложите строки сметы. Без данных не придумывайте суммы.",
        "Завершите списком действий. Проверьте факты, единицы измерения и источники.",
        "Подготовьте уникальные title и description, вступление и идею иллюстрации.",
    ])


def make_plan(keyword, journal):
    rows = Keyword.objects.filter(region=keyword.region, cluster=keyword.cluster)
    anchor = rows.first()
    section = "land" if tokens(anchor.phrase) & tokens("участок дренаж земля септик") else "build"
    plan = Plan(title=anchor.phrase[:200].capitalize(), section=section, focus=anchor.phrase,
                journal=journal, region=anchor.region,
                keywords="\n".join(rows.exclude(pk=anchor.pk).values_list("phrase", flat=True)[:25]))
    plan.brief = brief(plan)
    return plan
