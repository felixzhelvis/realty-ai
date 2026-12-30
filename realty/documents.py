from reportlab.platypus import Image

"""Printable PDF projection of a saved report, with embedded Cyrillic fonts."""

import re
from datetime import datetime
from io import BytesIO
from pathlib import Path
from threading import Lock
from xml.sax.saxutils import escape, quoteattr

from fastapi import HTTPException
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

INK, MUTED, BLUE = "#18253A", "#506079", "#1958D6"
LINE, PALE = "#DEE5EF", "#EFF5FF"
W, H = A4
FONT = "Agency"
BOLD = "AgencyBold"
_pdf_lock = Lock()


def _fonts():
    if FONT in pdfmetrics.getRegisteredFontNames():
        return
    mac = "/System/Library/Fonts/Supplemental/PTSans.ttc"
    for regular, bold, index in (
        (mac, mac, 7),
        (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            0,
        ),
        ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf", 0),
    ):
        if Path(regular).is_file() and Path(bold).is_file():
            pdfmetrics.registerFont(TTFont(FONT, regular))
            pdfmetrics.registerFont(TTFont(BOLD, bold, subfontIndex=index))
            return
    raise HTTPException(
        503, "Для экспорта нужен системный шрифт PT Sans или DejaVu Sans."
    )


def _paragraph(
    value, size=11, color=INK, bold=False, right=False, link=None, **options
):
    style = ParagraphStyle(
        "text",
        fontName=BOLD if bold else FONT,
        fontSize=size,
        leading=size * 1.24,
        textColor=colors.HexColor(color),
        alignment=TA_RIGHT if right else 0,
        splitLongWords=True,
        **options,
    )
    text = escape(re.sub(r"[\x00-\x1f]+", " ", str(value)))
    if link:
        text = f"<link href={quoteattr(link)}>{text}</link>"
    return Paragraph(text, style)


from .catalog import LABELS
from .images import decode


def number(x):
    return (
        f"{x:,.2f}".rstrip("0").rstrip(".").replace(",", " ").replace(".", ",")
        if isinstance(x, (float, int))
        else str(x or "—")
    )


def render(items, kind, pictures, history):
    out = BytesIO()
    with _pdf_lock:
        _fonts()
        doc = SimpleDocTemplate(
            out,
            pagesize=A4,
            leftMargin=36,
            rightMargin=36,
            topMargin=60,
            bottomMargin=50,
            title="Realty AI",
        )

        def page(c, d):
            c.setFillColor(colors.HexColor("#145342"))
            c.setFont(BOLD, 14)
            c.drawString(40, H - 37, "Realty AI")
            c.setFont(FONT, 10)
            c.drawRightString(W - 40, H - 37, datetime.now().strftime("%d.%m.%Y"))
            c.drawString(
                40, 25, "Цены предложений по локальным данным. Не отчёт об оценке."
            )
            c.drawRightString(W - 40, 25, str(d.page))

        title = {
            "card": "Карточка объекта",
            "set": "Подборка объектов",
            "compare": "Сравнение предложений",
            "research": "Исследование предложений",
        }[kind]
        story = [_paragraph(title, 21, bold=True), Spacer(1, 14)]
        if kind in ("compare", "research", "set"):
            rows = [
                [
                    _paragraph(x, 9, "#ffffff", True)
                    for x in (
                        "Объект / город",
                        "Сделка",
                        "м²",
                        "Цена, ₽",
                        "₽/м²",
                        "Источник",
                    )
                ]
            ]
            for x in items:
                row = [
                    x["title"] + " · " + x["city"],
                    x["deal"],
                    x["area"],
                    x["price"],
                    x["rate"],
                    x["source"],
                ]
                rows.append([_paragraph(number(v), 9) for v in row])
            story.extend(
                [
                    Table(
                        rows,
                        colWidths=[155, 63, 51, 95, 74, 72],
                        repeatRows=1,
                        style=TableStyle(
                            [
                                (
                                    "BACKGROUND",
                                    (0, 0),
                                    (-1, 0),
                                    colors.HexColor("#145342"),
                                ),
                                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("LINEBELOW", (0, 1), (-1, -1), 0.5, colors.lightgrey),
                            ]
                        ),
                    ),
                    Spacer(1, 14),
                ]
            )
        for i, x in enumerate(items):
            if kind in ("card", "set"):
                story.append(
                    _paragraph(
                        x["title"], 15, bold=True, spaceBefore=10, keepWithNext=True
                    )
                )
                story.append(
                    _paragraph(
                        x["source"] + " · " + number(x["rate"]) + " ₽/м²",
                        11,
                        "#145342",
                        True,
                    )
                )
                if i < 25 and x["id"] in pictures:
                    im, _ = decode(pictures[x["id"]])
                    im.thumbnail((750, 475))
                    buf = BytesIO()
                    im.save(buf, "JPEG")
                    story.append(
                        Image(
                            buf,
                            width=im.width * 0.48,
                            height=im.height * 0.48,
                            hAlign="LEFT",
                        )
                    )
                for k, label in LABELS.items():
                    if k != "title" and x[k] not in ("", None):
                        story.append(
                            _paragraph(
                                label + " · " + number(x[k]),
                                10,
                                spaceBefore=4,
                                link=x[k] if k == "url" else None,
                            )
                        )
            elif x["url"]:
                story.append(
                    _paragraph(x["title"] + " · " + x["url"], 10, link=x["url"])
                )
        for entry in history:
            story.append(
                _paragraph(
                    entry["label"] + " · " + entry["at"][:10],
                    12,
                    bold=True,
                    spaceBefore=10,
                    keepWithNext=True,
                )
            )
            story.extend(
                _paragraph(t, 10) for t in entry["body"].splitlines() if t.strip()
            )
        doc.build(story, onFirstPage=page, onLaterPages=page)
    return out.getvalue()
