import base64
import os
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

import requests
from django.db import transaction
from django.utils import timezone

from .models import Plan, Position
from .semantics import store


def credentials():
    keys = ("WORDSTAT_TOKEN", "WORDSTAT_FOLDER_ID")
    values = {key: os.getenv(key, "") for key in keys}
    file = os.environ.get("WORDSTAT_ENV_FILE")
    if file:
        for line in Path(file).read_text().splitlines():
            key, _, value = line.partition("=")
            if key.strip() in keys and not values[key.strip()]:
                values[key.strip()] = value.strip().strip("'\"")
    if not all(values.values()):
        raise ValueError("Не настроены WORDSTAT_TOKEN и WORDSTAT_FOLDER_ID у рабочего процесса.")
    return tuple(values[k] for k in keys)


def cloud(path, payload):
    token, folder = credentials()
    scheme = "Api-Key" if token.startswith("AQVN") else "Bearer"
    response = requests.post("https://searchapi.api.cloud.yandex.net/v2/" + path,
        headers={"Authorization": f"{scheme} {token}"}, json={**payload, "folderId": folder},
        timeout=(5, 40), allow_redirects=False)
    if response.status_code != 200:
        raise ValueError(f"Яндекс вернул HTTP {response.status_code}. Проверьте права и квоту.")
    return response.json()


def collect(phrase, region):
    data = cloud("wordstat/topRequests", {"phrase": phrase, "regions": [str(region)], "numPhrases": 150})
    today = timezone.localdate()
    rows = [(item["phrase"], phrase, item["count"], today) for item in data.get("results", [])]
    if "totalCount" in data:
        rows.append((phrase, phrase, data["totalCount"], today))
    if not rows:
        raise ValueError("Яндекс не вернул фраз.")
    return f"Обновлено фраз: {store(rows, region)}"


def rank(plan, cfg):
    domain = cfg.domain.lower()
    data = cloud("web/search", {
        "query":{"searchType":"SEARCH_TYPE_RU","queryText":plan.focus},
        "region":str(plan.region), "responseFormat":"FORMAT_XML",
        "groupSpec":{"groupMode":"GROUP_MODE_FLAT","groupsOnPage":"100","docsInGroup":"1"},
    })
    root = ElementTree.fromstring(base64.b64decode(data["rawData"]))
    docs = root.findall(".//doc")
    if not docs or root.find(".//error") is not None:
        raise ValueError("Поиск не вернул результатов.")
    position, landing = None, ""
    for i, doc in enumerate(docs[:100], 1):
        url = doc.findtext("url") or ""
        host = urlsplit(url).hostname or ""
        if host == domain or host.endswith("." + domain):
            position, landing = i, url
            break
    query = dict(plan=plan, region=plan.region, phrase=plan.focus, domain=domain)
    with transaction.atomic():
        last = Position.objects.filter(**query).first()
        delta = (last.rank or 101) - (position or 101) if last else None
        Position.objects.create(**query, rank=position, url=landing, delta=delta)
        if delta is not None and delta <= -cfg.drop:
            Plan.objects.filter(pk=plan.pk).update(revision_needed=True)
    return f"Позиция домена: {position or 'не найден в выдаче'}"
