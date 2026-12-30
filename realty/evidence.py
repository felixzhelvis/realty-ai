import re

_STREET = r"(?:ул(?:ица|\.)?|проспект|пр-т|переулок|пер\.|бульвар|шоссе|проезд)"
_HOUSE = (
    r"(?:,\s*|\s+)(?:д(?:ом|\.)?\s*)?\d{1,4}[а-я]?(?:/\d+)?(?![\w/]|[.,]\d|\s*м[²2])"
)
_NAME = r"[а-яё][а-яё-]{1,30}"
_ADDRESS = re.compile(
    rf"(?<!\w)(?:{_STREET}\s+{_NAME}(?:\s+{_NAME}){{0,2}}|{_NAME}\s+{_STREET}){_HOUSE}",
    re.I,
)


_RELATED = re.compile(
    r"похожие (?:объекты|предложения|объявления|квартиры)|другие (?:объекты|предложения|объявления)|вам (?:также )?может понравиться|смотрите также|рекомендуем (?:объекты|посмотреть)",
    re.I,
)
N = r"\d{1,4}(?:[.,]\d{1,2})?"
M = r"(?:[0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3}){1,3}|\d{1,10})(?:[.,]\d{1,2})?"
UNIT = r"(?:м[²2]|кв\.?\s*м\.?)"
MONEY = r"(?:₽|руб(?:лей|ля|ль)?\.?|р\.)"
CORE = ("property_type", "deal", "city", "rooms", "area", "price", "active")
EXTRA = (
    "address",
    "district",
    "living_area",
    "kitchen_area",
    "floor",
    "floors",
    "year",
    "material",
    "repair",
    "balcony",
    "lift",
)
LABELS = {
    "property_type": "Тип объекта",
    "deal": "Тип сделки",
    "city": "Город",
    "rooms": "Комнат",
    "area": "Общая площадь",
    "price": "Полная цена",
    "active": "Актуальность",
    "address": "Адрес",
    "district": "Район",
    "living_area": "Жилая площадь",
    "kitchen_area": "Кухня",
    "floor": "Этаж",
    "floors": "Этажность",
    "year": "Год постройки",
    "material": "Материал дома",
    "repair": "Ремонт",
    "balcony": "Балкон",
    "lift": "Лифт",
}
ALGO = (
    "VERIFIED",
    "PARTIALLY_VERIFIED",
    "MANUALLY_VERIFIED",
    "REQUIRES_REVIEW",
    "INACCESSIBLE",
    "REJECTED",
    "DUPLICATE",
    "ARCHIVED",
)
REL = re.compile(
    _RELATED.pattern
    + r"|рекомендуемые квартиры|похожие варианты|другие квартиры|другие объявления",
    re.I,
)
NUMBER_WORD = {
    "девяти": 9,
    "пяти": 5,
    "трех": 3,
    "трёх": 3,
    "семи": 7,
    "двух": 2,
    "восьми": 8,
    "десяти": 10,
    "двенадцати": 12,
    "шести": 6,
    "четырех": 4,
    "четырёх": 4,
}


def num(x):
    return float(re.sub(r"\s", "", str(x)).replace(",", "."))


def finite_num(n, lo, hi):
    return isinstance(n, (int, float)) and not isinstance(n, bool) and lo <= n <= hi


def money_val(n, scale):
    return num(n) * (
        1000000 if scale and scale.lower().startswith("млн") else 1000 if scale else 1
    )


def _scope(text):
    return REL.split(text, maxsplit=1)[0][:120000]


def scan(s, city, method="visible_text"):
    """Match only named values or unambiguous groups in ONE bounded primary text."""
    facts = []

    def add(k, v, e):
        if (
            len(facts) < 240
            and e
            and len(e) <= 170
            and not re.search(
                r"@|(?:\+7|8)[ -]?\(?\d{3}\)?[ -]?\d{3}[ -]?\d{2}[ -]?\d{2}", e
            )
        ):
            facts.append(
                {
                    "field": k,
                    "value": v,
                    "method": method,
                    "quote": e,
                    "status": "observed",
                }
            )

    def matches(p):
        return re.finditer(p, s, re.I)

    for k, p, v in [
        ("property_type", r"\bквартир[а-яё]*", "apartment"),
        (
            "property_type",
            r"\b(?:дол[яюи]|продажа комнаты|продажа дома|апартаменты)\b",
            "other",
        ),
        ("deal", r"\b(?:продажа|прода[её]тся|прода[юеё]м|купить)\b", "sale"),
        ("deal", r"\b(?:аренда|сда[её]тся|посуточно|в аренду)\b", "rent"),
        (
            "active",
            r"\b(?:объявление (?:активно|актуально|действует)|активное объявление|объект в продаже|статус\s*:\s*в продаже)\b",
            "active",
        ),
        (
            "active",
            r"\b(?:снят[оа]? с (?:продажи|публикации)|архивное объявление|внес[её]н аванс|объявление (?:снято|устарело))\b",
            "archived",
        ),
    ]:
        for m in matches(p):
            if (
                k == "active"
                and v == "active"
                and re.search(
                    r"(?:не\s+|не является\s+)$",
                    s[max(0, m.start() - 18) : m.start()],
                    re.I,
                )
            ):
                continue
            add(k, v, m[0])
    for name in [city]:
        if name and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", s, re.I):
            for m in matches(
                r"(?:Московск(?:ая|ой)\s+област[ьи]\s*[,;·:-]+\s*(?:город\s+|г\.\s*)?|(?:город|г\.|Адрес\s*:)\s+)"
                + re.escape(name)
                + r"(?!\w)"
            ):
                add("city", name, m[0])
            if not any(f["field"] == "city" and f["value"] == name for f in facts):
                m = re.search(re.escape(name), s, re.I)
                add("city", name, m[0])
    addresses = list(_ADDRESS.finditer(s))[:100]
    for m in addresses:
        add("address", m[0], m[0])
    for m in matches(
        r"(?<!\w)([1-9])\s*[-–]?\s*(?:комнатн[а-яё]*|комн\.?|к(?:\.|\b))(?!\w)"
    ):
        add("rooms", int(m[1]), m[0])
    for m in matches(
        r"\b(одно|двух|тр[её]х|четыр[её]х|пяти)комнатн[а-яё]*|\b(двушка|тр[её]шка|однушка)\b"
    ):
        stem = (m[1] or m[2]).lower().replace("ё", "е")
        add(
            "rooms",
            {
                "одно": 1,
                "однушка": 1,
                "двух": 2,
                "двушка": 2,
                "трех": 3,
                "трешка": 3,
                "четырех": 4,
                "пяти": 5,
            }[stem],
            m[0],
        )
    areas = []
    for m in matches(
        rf"(?<![\d.,/])({N})\s*/\s*({N})\s*/\s*({N})(?:\s*{UNIT})?(?![\d/])"
    ):
        areas.append(m.span())
        for k, v in zip(("area", "living_area", "kitchen_area"), m.groups()):
            add(k, num(v), m[0])
    for k, label in [
        ("kitchen_area", r"площадь\s+кухни|кухн[яи]"),
        ("living_area", r"жил(?:ая|ой)(?:\s+площадь)?|площадь\s+жилая"),
        ("area", r"общ(?:ая|ей)(?:\s+площадь)?|площадь\s+общая"),
    ]:
        for m in matches(
            rf"(?<!\w)(?:{label})\s*[:=–-]?\s*({N})(?:\s*{UNIT})?(?![\d]|[.,]\d)"
        ):
            areas.append(m.span())
            add(k, num(m[1]), m[0])
    for m in matches(rf"(?<![\w.,/])({N})\s*{UNIT}"):
        if any(m.start() < b and m.end() > a for a, b in areas):
            continue
        # A reversed label, rate, balcony/bedroom, or unrelated room size is not total.
        tail = s[m.end() : m.end() + 28]
        pre = s[max(0, m.start() - 26) : m.start()]
        if re.match(
            r"\s*[,;:-]?\s*(?:кухн|жил(?:ая|ой)|балкон|комнат[аы]\b|спальн)", tail, re.I
        ):
            continue
        if re.search(
            r"(?:балкон\w*|комнат[аы]|спальн\w*|санузел|лоджи\w*|сотк\w*)\s*[:—-]?\s*$",
            pre,
            re.I,
        ):
            continue
        if re.search(r"(?:₽|руб\.?)\s*/\s*$", pre, re.I):
            continue
        add("area", num(m[1]), m[0])
    for m in matches(
        rf"(?<![\w.,])({M})\s*(?:(млн\.?|тыс\.?)(?:\s*{MONEY})?|({MONEY}))(?!\w)"
    ):
        pre = s[max(0, m.start() - 32) : m.start()]
        tail = s[m.end() : m.end() + 32]
        if (
            re.search(
                r"(?:\bот|\bдо|за метр|за м²|ипотека|в месяц|цена метра|цена за м²|плат[её]ж|скидка|задаток|первоначальный взнос|стоимость ремонта|кадастровая стоимость|комиссия)\s*[:=]?\s*$",
                pre,
                re.I,
            )
            or re.match(
                r"\s*\.?\s*(?:/|за\s+(?:кв|м[²2е])|в месяц|в мес|[-–—]\s*\d)",
                tail,
                re.I,
            )
            or re.search(r"\d\s*[-–—]\s*$", pre)
        ):
            continue
        v = money_val(m[1], m[2])
        if finite_num(v, 100000, 10000000000):
            add("price", v, m[0])
    for m in matches(
        r"(?<![\d/])(?:этаж\s*[:=]?\s*)?(\d{1,2})\s*(?:/|из)\s*(\d{1,2})(?![\d/])"
    ):
        if any(m.start() < b and m.end() > a for a, b in areas):
            continue
        if any(m.start() < a.end() and m.end() > a.start() for a in addresses):
            continue
        if 0 < int(m[1]) <= int(m[2]):
            add("floor", int(m[1]), m[0])
            add("floors", int(m[2]), m[0])
    for m in matches(
        r"\b(\d{1,2})[- ]?й этаж (" + "|".join(NUMBER_WORD) + r")этажного дома"
    ):
        add("floor", int(m[1]), m[0])
        add("floors", NUMBER_WORD[m[2].lower()], m[0])
    for k, p in [
        ("year", r"год постройки\s*[:=]?\s*((?:19|20)\d{2})"),
        (
            "material",
            r"материал (?:дома|стен)\s*[:=]\s*(кирпич[а-яё]*|панел[а-яё]*|монолит[а-яё]*)",
        ),
        (
            "repair",
            r"ремонт\s*[:=]\s*(косметический|капитальный|евроремонт|без ремонта)",
        ),
        ("balcony", r"балкон\s*[:=]\s*(есть|нет)"),
        ("lift", r"лифт\s*[:=]\s*(есть|нет)"),
        ("district", r"район\s*[:=]\s*([А-ЯЁ][а-яё-]{2,30})"),
    ]:
        for m in matches(p):
            add(k, int(m[1]) if k == "year" else m[1].casefold(), m[0])
    return facts
