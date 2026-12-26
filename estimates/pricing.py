from decimal import Decimal

from django.templatetags.static import static

from .models import GROUPS


def catalog(settings):
    options = {key: [] for key in ["region", "floor", *GROUPS]}
    for block in settings.catalog:
        data = block.value
        key = data.get("group", block.block_type)
        item = {"name": data["name"], "code": data["code"]}
        if block.block_type == "rate":
            item["price"] = int(data["price"])
            if data.get("image"):
                item["image"] = data["image"].get_rendition("max-420x300|format-webp").url
            elif key == "wall" and item["code"] in ("frame", "wood", "blocks"):
                item["image"] = static(f"estimates/{item['code']}.webp")
        else:
            item["factor"] = int(Decimal(data["factor"]) * 1000)
        options[key].append(item)
    return options


def money(value):
    if type(value) is not int or not 0 <= value <= 9999999999:
        raise ValueError("Введите целую сумму от 0 до 9 999 999 999 ₽.")
    return value


def text(value, limit=80):
    if not isinstance(value, str) or not value.strip() or len(value)>limit or not value.isprintable():
        raise ValueError("Укажите название длиной до 80 символов.")
    return value.strip()


def calculate(options, state):
    if not isinstance(state, dict) or type(state.get("area")) is not int or not 30 <= state["area"] <= 500:
        raise ValueError("Общая площадь должна быть от 30 до 500 м².")
    edits, extras = state.get("edits", {}), state.get("extras", [])
    if (not isinstance(edits,dict) or set(edits)-GROUPS.keys() or not isinstance(extras,list)
            or len(extras)>20 or not all(isinstance(e,dict) for e in extras)):
        raise ValueError("Проверьте строки сметы. Можно добавить до 20 расходов.")
    choices = {}
    for key, variants in options.items():
        try:
            choices[key] = next(v for v in variants if v["code"] == state.get(key))
        except StopIteration:
            raise ValueError("Варианты расчёта изменились. Обновите страницу.")
    region = choices["region"]
    floor = choices["floor"]
    area = state["area"]
    rows = []
    for key, label in GROUPS.items():
        item = choices[key]
        level = 1000 if key in ("services", "finish") else floor["factor"]
        base = (area * item["price"] * region["factor"] * level + 500000) // 1000000
        amount = money(edits[key]) if key in edits else base
        rows.append(dict(label=label, choice=item["name"], rate=item["price"], amount=amount,
                         manual=key in edits, base=base))
    for extra in extras:
        rows.append(dict(label=text(extra.get("name")), choice="Доплата",
                         amount=money(extra.get("amount")), manual=True))
    total = sum(row["amount"] for row in rows)
    return dict(area=area, region=region["name"], floor=floor["name"], rows=rows, total=total,
                unit=(total+area//2)//area, regional=region["factor"]/1000, level=floor["factor"]/1000)
