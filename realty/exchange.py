"""Bounded spreadsheet input. Values only, no workbook execution or external relations."""

import csv
import datetime
import io
import re
import zipfile

import openpyxl
from defusedxml.ElementTree import fromstring
from fastapi import HTTPException
from openpyxl.styles import Font, PatternFill

from .catalog import ALIASES, LABELS, fingerprint, identities, norm, validate

MAX_ROWS = 3000


def read_file(name, data, sheet):
    try:
        if len(data) > 5 * 1024**2:
            raise ValueError
        if name.lower().endswith(".xlsx"):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                files = z.infolist()
                if (
                    len(files) > 350
                    or sum(f.file_size for f in files) > 25 * 1024**2
                    or any(
                        "vbaproject" in f.filename.lower()
                        or "externallinks/" in f.filename.lower()
                        for f in files
                    )
                ):
                    raise ValueError
                for f in files:
                    if f.filename.endswith((".xml", ".rels")):
                        raw = z.read(f)
                        if len(raw) > 12 * 1024**2:
                            raise ValueError
                        if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
                            raise ValueError
                        if f.filename.endswith(".rels") and any(
                            x.get("TargetMode") == "External"
                            and not x.get("Type", "").endswith("/hyperlink")
                            for x in fromstring(raw)
                        ):
                            raise ValueError
            wb = openpyxl.load_workbook(
                io.BytesIO(data), read_only=True, data_only=False, keep_links=False
            )
            names = wb.sheetnames
            if sheet < 0 or sheet >= len(names):
                raise ValueError
            ws = wb[names[sheet]]
            if (ws.max_column or 0) > 80 or (ws.max_row or 0) > MAX_ROWS + 1:
                raise ValueError
            ws.reset_dimensions()

            def cell(x):
                if x.data_type in ("f", "e"):
                    return None
                if isinstance(x.value, datetime.datetime):
                    return x.value.date().isoformat()
                return "" if x.value is None else str(x.value)

            rows = []
            for line in ws.iter_rows():
                if len(line) > 80 or len(rows) > MAX_ROWS:
                    raise ValueError
                rows.append([cell(x) for x in line])
            wb.close()
        elif name.lower().endswith(".csv"):
            try:
                raw = data.decode("utf-8-sig")
            except UnicodeError:
                raw = data.decode("cp1251")
            names = ["CSV"]
            header = raw.splitlines()[0]
            rows = []
            for line in csv.reader(
                io.StringIO(raw), delimiter=max(";\t,", key=header.count), strict=True
            ):
                if len(line) > 80 or len(rows) > MAX_ROWS:
                    raise ValueError
                rows.append(line)
        else:
            raise ValueError
        if (
            not rows
            or not rows[0]
            or not all(isinstance(x, str) and len(x) <= 180 for x in rows[0])
        ):
            raise ValueError
        return names, rows[0], rows[1:]
    except Exception:
        raise HTTPException(
            422,
            "Не удалось прочитать файл. Нужен XLSX без макросов или CSV, до 5 МБ, 80 столбцов и 3000 строк.",
        ) from None


def preview(headers, lines, existing, mapping, strategy):
    if mapping is None:
        aliases = {
            norm(v): k
            for k in LABELS
            for v in [k, LABELS[k], *ALIASES.get(k, "").split("|")]
        }
        mapping = {
            aliases[norm(h)]: i for i, h in enumerate(headers) if norm(h) in aliases
        }
    if (
        not isinstance(mapping, dict)
        or not all(
            k in LABELS and type(i) == int and 0 <= i < len(headers)
            for k, i in mapping.items()
        )
        or len(set(mapping.values())) != len(mapping)
    ):
        raise HTTPException(422, "Проверьте соответствие столбцов")
    keys = {x: item for item in existing for x in identities(item)}
    prints = {fingerprint(item) for item in existing}
    seen = set()
    rows = []
    targets = set()
    for n, row in enumerate(lines, 2):
        if not any(row) and None not in row:
            continue
        raw = {k: row[i] for k, i in mapping.items() if i < len(row)}
        info = dict(line=n, title=str(raw.get("title") or raw.get("city") or "—")[:90])
        try:
            if None in row:
                raise ValueError("Формула или ошибка Excel")
            if len(row) > len(headers) and any(row[len(headers) :]):
                raise ValueError("Лишние значения")
            valid = validate(raw)
            ids = identities(valid)
            matches = {keys[x]["id"]: keys[x] for x in ids if x in keys}
            if len(matches) > 1:
                raise ValueError("Идентификаторы указывают на разные объекты")
            if ids & seen:
                raise ValueError("Повтор идентификатора в файле")
            target = next(iter(matches.values()), None)
            if target and target["id"] in targets:
                raise ValueError("Повтор объекта в файле")
            if target and strategy == "update":
                merged = {
                    **target,
                    **{k: v for k, v in raw.items() if v not in (None, "")},
                    "uid": target["uid"],
                }
                valid = validate(merged)
                info.update(
                    action="update",
                    target=target["id"],
                    changes=[LABELS[k] for k in LABELS if target[k] != valid[k]],
                )
                if not info["changes"]:
                    info.update(action="skip", reason="Без изменений")
            elif target or fingerprint(valid) in prints:
                info.update(action="skip", reason="Дубликат")
            else:
                info.update(action="add")
            seen.update(ids)
            prints.add(fingerprint(valid))
            if target:
                targets.add(target["id"])
            info.update(values=valid)
        except ValueError as e:
            info.update(action="error", reason=str(e)[:150])
        rows.append(info)
    return dict(
        mapping=mapping,
        rows=rows,
        counts={
            a: sum(r["action"] == a for r in rows)
            for a in ("add", "update", "skip", "error")
        },
    )


def export(items, fmt):
    def safe(x):
        if isinstance(x, str) and re.match(r"^[\s\ufeff]*[=+@-]", x):
            return "'" + x
        return x

    matrix = [list(LABELS.values())] + [[safe(d.get(k)) for k in LABELS] for d in items]
    if fmt == "csv":
        buf = io.StringIO()
        csv.writer(buf, delimiter=";", quoting=csv.QUOTE_ALL).writerows(matrix)
        return buf.getvalue().encode("utf-8-sig")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Объекты"
    ws.freeze_panes = "C2"
    for row in matrix:
        ws.append(row)
    for c in ws[1]:
        c.font = Font(color="FFFFFF", bold=True)
        c.fill = PatternFill("solid", fgColor="17473B")
        ws.column_dimensions[c.column_letter].width = max(
            18, len(c.value) + 5, 36 if c.value in ("Название", "Описание") else 0
        )
    ws.auto_filter.ref = ws.dimensions
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
