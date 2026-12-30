"""Common field dictionary for forms, data exchange and comparisons."""

import re
import statistics
import uuid
from datetime import date
from urllib.parse import urlsplit

from fastapi import HTTPException

LABELS = dict(
    uid="ID",
    crm="ID CRM",
    title="Название",
    kind="Тип недвижимости",
    deal="Тип сделки",
    region="Регион",
    city="Город",
    district="Район",
    street="Улица",
    house="Дом",
    rooms="Комнаты",
    area="Общая площадь",
    living="Жилая площадь",
    kitchen="Площадь кухни",
    floor="Этаж",
    floors="Этажность",
    year="Год постройки",
    material="Материал дома",
    repair="Ремонт",
    price="Стоимость",
    description="Описание",
    infra="Инфраструктура",
    url="Ссылка",
    added="Дата добавления",
    status="Статус",
    extra="Дополнительные характеристики",
)
ALIASES = dict(
    uid="internal id|внутренний идентификатор|внутренний id",
    crm="external id|crm id|внешний идентификатор crm|внешний id",
    title="name|название объекта",
    kind="property type|тип|type|объект",
    deal="transaction|deal type|сделка",
    district="neighborhood|район города",
    street="address|адрес",
    house="house number|номер дома",
    rooms="количество комнат|комнат|room count",
    area="total area|size|площадь|общая площадь м²",
    living="living area",
    kitchen="кухня|kitchen area",
    floors="total floors|этажей|этажей в доме",
    year="год|year built",
    material="building material",
    repair="состояние|состояние ремонта|condition|renovation",
    price="цена|стоимость ₽|цена руб|цена ₽|cost",
    infra="infrastructure",
    url="listing url|ссылка на объявление|link",
    added="date added|date|дата",
    extra="features|notes|примечание|характеристики",
)
LIMITS = dict(
    area=(0.01, 1e7),
    living=(0, 1e7),
    kitchen=(0, 1e7),
    rooms=(0, 150),
    floor=(-10, 300),
    floors=(1, 300),
    year=(1500, 2150),
    price=(1, 1e13),
)


def norm(x):
    return re.sub(r"[^а-яa-z0-9]", "", str(x).casefold().replace("ё", "е"))


def clean_url(value):
    if not value:
        return ""
    try:
        u = urlsplit(value)
        host = u.hostname or ""
        if (
            u.scheme != "https"
            or u.username
            or u.password
            or u.port not in (443, None)
            or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,20}", host)
            or host.endswith((".internal", ".local", ".localhost", ".lan"))
            or "\\" in value
            or any(c.isspace() for c in value)
        ):
            raise ValueError
        return "https://" + host + u.path.rstrip("/")
    except ValueError:
        raise ValueError(
            "Нужна публичная HTTPS-ссылка без логина и нестандартного порта"
        ) from None


def validate(data):
    if not isinstance(data, dict):
        raise ValueError("Ожидается карточка")
    d = {}
    for k, label in LABELS.items():
        v = data.get(k)
        s = str(v if v is not None else "").strip()
        if len(s) > (
            3500 if k in ("extra", "description", "infra") else 500
        ) or re.search(r"[\x00-\x08\x0b-\x1f]", s):
            raise ValueError(label + " · недопустимое значение")
        if k in LIMITS:
            if not s:
                d[k] = None
                continue
            s = re.sub(r"\s", "", s).replace(",", ".")
            if k == "price":
                s = re.sub(r"(₽|руб\.?|rub)$", "", s, flags=re.I)
            if k in ("area", "living", "kitchen"):
                s = re.sub(r"(м[²2]|кв\.?м\.?|m[²2])$", "", s, flags=re.I)
            if not re.fullmatch(r"-?\d+(?:\.\d+)?", s):
                raise ValueError(label + " · ожидается число")
            n = float(s)
            lo, hi = LIMITS[k]
            if (
                not lo <= n <= hi
                or k in ("rooms", "floor", "floors", "year")
                and not n.is_integer()
            ):
                raise ValueError(label + " · проверьте диапазон")
            d[k] = int(n) if n.is_integer() else n
        else:
            d[k] = s
    for k in ["city", "kind", "deal", "area"]:
        if not d[k]:
            raise ValueError("Заполните поле «" + LABELS[k] + "»")
    for k, mapping in [
        (
            "deal",
            {
                "sale": "Продажа",
                "rent": "Аренда",
                "продажа": "Продажа",
                "аренда": "Аренда",
            },
        ),
        (
            "kind",
            {
                "flat": "Квартира",
                "apartment": "Квартира",
                "house": "Дом",
                "land": "Участок",
                "studio": "Студия",
                "commercial": "Коммерция",
                "земельный участок": "Участок",
                "загородный дом": "Дом",
                "коммерческая недвижимость": "Коммерция",
            },
        ),
    ]:
        d[k] = mapping.get(d[k].casefold(), d[k].capitalize())
    if d["deal"] not in ("Продажа", "Аренда"):
        raise ValueError("Сделка · продажа или аренда")
    if (d["living"] or 0) + (d["kitchen"] or 0) > d["area"] + 1e-6:
        raise ValueError("Жилая площадь и кухня больше общей площади")
    if d["floors"] and (d["floor"] or 0) > d["floors"]:
        raise ValueError("Этаж выше этажности дома")
    d["url"] = clean_url(d["url"])
    d["uid"] = d["uid"] or uuid.uuid4().hex[:12]
    d["title"] = d["title"] or f"{d['kind']} · {d['city']}, {d['area']} м²"
    d["status"] = d["status"] or "В работе"
    d["added"] = d["added"] or date.today().isoformat()
    try:
        date.fromisoformat(d["added"])
    except ValueError:
        raise ValueError("Дата добавления · используйте ГГГГ-ММ-ДД") from None
    return d


def identities(d):
    return {(k, str(d[k]).casefold()) for k in ["uid", "crm", "url"] if d.get(k)}


def fingerprint(d):
    return tuple(
        str(d[k]).casefold()
        for k in [
            "kind",
            "city",
            "district",
            "street",
            "house",
            "deal",
            "rooms",
            "area",
            "floor",
            "price",
            "title",
        ]
    )


def summary(items):
    if len({(i["kind"], i["deal"]) for i in items}) > 1:
        raise HTTPException(422, "Выберите один тип объекта и одну сделку")
    stats = {"count": len(items)}
    for k in ("price", "rate"):
        values = [i[k] for i in items if i[k] is not None]
        stats[k] = {
            name: round(fn(values), 2) if values else (0 if name == "n" else None)
            for name, fn in [
                ("mean", statistics.mean),
                ("median", statistics.median),
                ("min", min),
                ("max", max),
                ("n", len),
            ]
        }
    return stats


WEIGHTS = dict(city=18, district=12, rooms=15, area=25, floor=5, repair=10, price=15)


def similar(target, items):
    hits = []
    for d in items:
        if (
            d["id"] == target["id"]
            or d["deal"] != target["deal"]
            or d["kind"] != target["kind"]
            or d["archived"]
        ):
            continue
        why = []
        score = 0
        for k, w in WEIGHTS.items():
            if k == "district" and d["city"].casefold() != target["city"].casefold():
                continue
            a, b = d[k], target[k]
            if a in ("", None) or b in ("", None):
                continue
            part = (
                max(0, 1 - abs(a - b) / max(a, b))
                if k in ("area", "price")
                else int(str(a).casefold() == str(b).casefold())
            )
            score += part * w
            if part >= 0.85:
                why.append(
                    LABELS[k] + (f" ±{round((1 - part) * 100)}%" if part < 1 else "")
                )
        if why:
            hits.append(dict(id=d["id"], score=round(score, 1), why=why))
    return sorted(hits, key=lambda x: -x["score"])[:10]
