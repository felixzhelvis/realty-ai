import hashlib
import json
import os
import re
import sqlite3
import time
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import catalog as cat
from . import documents, exchange, images, providers

ROOT = Path(__file__).resolve().parents[1]
if os.getenv("REALTY_NO_ENV") != "1":
    load_dotenv(ROOT / ".env", interpolate=False)
DB = Path(os.environ.get("REALTY_HOME", ROOT / "local_data")) / "workspace.sqlite3"


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def fail(message, code=422):
    raise HTTPException(code, message)


@contextmanager
def db(write=False):
    c = sqlite3.connect(DB, timeout=8)
    c.row_factory = sqlite3.Row
    try:
        with c:
            c.execute("pragma foreign_keys=on")
            c.execute("begin immediate" if write else "begin")
            yield c
    finally:
        c.close()


@asynccontextmanager
async def startup(app):
    DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with db(True) as c:
        c.executescript("""
  create table if not exists items(id integer primary key autoincrement, data text not null, source text not null, archived integer default 0, version integer default 1);
  create table if not exists history(id integer primary key, item integer references items on delete cascade, kind text,label text,body text,at text);
  create table if not exists photos(id integer primary key autoincrement,item integer references items on delete cascade,original integer, label text,mime text,blob blob);
  create table if not exists ledger(id integer primary key, at text, task text, provider text,model text, status text,ms integer,input integer,output integer,cost real);
  """)
        c.execute("update ledger set status='Прервано' where status='В процессе'")
    yield


app = FastAPI(lifespan=startup, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def guard(req: Request, next):
    host = req.headers.get("host", "")
    if (
        not re.fullmatch(r"(?:127\.0\.0\.1|localhost)(?::\d+)?", host)
        or req.headers.get("origin") not in (None, "http://" + host)
        or req.headers.get("sec-fetch-site") == "cross-site"
    ):
        return Response(status_code=403)
    if req.method not in ("GET", "HEAD"):
        size = req.headers.get("content-length", "")
        if (
            not size.isdecimal()
            or len(size) > 9
            or int(size) > 13 * 1024**2
            or req.headers.get("transfer-encoding")
        ):
            return JSONResponse({"detail": "Превышен размер файла"}, 413)
        if req.headers.get("x-realty") != "1":
            return Response(status_code=403)
    response = await next(req)
    response.headers.update(
        {
            "Content-Security-Policy": "default-src 'self'; font-src 'self' data:; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
        }
    )
    return response


@app.exception_handler(RequestValidationError)
async def invalid(r, e):
    return JSONResponse({"detail": "Проверьте поля и формат запроса."}, 422)


@app.exception_handler(ValueError)
async def bad(r, e):
    return JSONResponse({"detail": str(e)[:180]}, 422)


def items(c):
    return [
        dict(
            json.loads(x["data"]),
            id=x["id"],
            version=x["version"],
            source=x["source"],
            archived=bool(x["archived"]),
            rate=round(d["price"] / d["area"], 2) if d["price"] else None,
        )
        for x in c.execute("select * from items order by id desc")
        for d in [json.loads(x["data"])]
    ]


def one(c, i):
    row = c.execute("select * from items where id=?", (i,)).fetchone()
    if not row:
        fail("Объект не найден", 404)
    return json.loads(row["data"])


def save(c, data, source, i=None):
    raw = json.dumps(data, ensure_ascii=False)
    if i:
        c.execute("update items set data=?,version=version+1 where id=?", (raw, i))
        return i
    return c.execute(
        "insert into items(data,source) values(?,?)", (raw, source)
    ).lastrowid


def history(c, i, kind, label, body):
    c.execute(
        "insert into history(item,kind,label,body,at) values(?,?,?,?,?)",
        (i, kind, label, body, now()),
    )


@app.get("/api/state")
def state():
    with db() as c:
        return dict(
            items=items(c),
            labels=cat.LABELS,
            providers=providers.config(),
            ops=[dict(x) for x in c.execute("select * from ledger order by id desc")],
            photos=[
                dict(x)
                for x in c.execute(
                    "select id,item,original,label from photos order by id desc"
                )
            ],
        )


@app.post("/api/items")
def write(data: dict):
    with db(True) as c:
        i = data.get("id")
        if i is not None and (
            type(i) != int
            or not 1 <= i < 2**63
            or type(data.get("version")) != int
            or not 1 <= data["version"] < 2**63
        ):
            fail("Проверьте версию объекта")
        d = cat.validate(data)
        if (
            i
            and not c.execute(
                "select 1 from items where id=? and version=?", (i, data.get("version"))
            ).fetchone()
        ):
            fail("Карточка изменилась. Обновите страницу.", 409)
        for other in items(c):
            if other["id"] != i and cat.identities(other) & cat.identities(d):
                fail("Такой ID, ID CRM или ссылка уже есть", 409)
        return save(c, d, "Вручную", i)


class Selection(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=3000)


def selection(c, s):
    byid = {d["id"]: d for d in items(c)}
    if not set(s.ids) <= byid.keys():
        fail("Выборка изменилась", 409)
    return [byid[i] for i in dict.fromkeys(s.ids)]


@app.post("/api/group/{action}")
def bulk(action: Literal["archive", "restore", "delete"], s: Selection):
    with db(True) as c:
        selection(c, s)
        if action == "delete":
            c.executemany("delete from items where id=?", [(i,) for i in s.ids])
        else:
            c.executemany(
                "update items set archived=?,version=version+1 where id=?",
                [(int(action == "archive"), i) for i in s.ids],
            )
    return True


@app.post("/api/stats")
def stats(s: Selection):
    with db() as c:
        return cat.summary(selection(c, s))


@app.get("/api/items/{i}")
def details(i: int):
    with db() as c:
        return dict(
            similar=cat.similar(dict(one(c, i), id=i), items(c)),
            history=[
                dict(x)
                for x in c.execute(
                    "select * from history where item=? order by id desc", (i,)
                )
            ],
        )


@app.post("/api/import")
def upload(
    file: UploadFile,
    sheet: int = Form(0),
    mapping: str = Form("null"),
    strategy: Literal["skip", "update"] = Form("skip"),
    confirm: str = Form(""),
):
    raw = file.file.read(5242881)
    names, headers, lines = exchange.read_file(file.filename or "", raw, sheet)
    with db(bool(confirm)) as c:
        existing = items(c)
        result = exchange.preview(
            headers, lines, existing, json.loads(mapping), strategy
        )
        stamp = hashlib.sha256(
            raw
            + json.dumps(
                [
                    sheet,
                    result["mapping"],
                    strategy,
                    [(i["id"], i["version"]) for i in existing],
                ],
                sort_keys=True,
            ).encode()
        ).hexdigest()
        if confirm:
            if confirm != stamp:
                fail("Изменились данные. Повторите предпросмотр.", 409)
            for r in result["rows"]:
                if r["action"] in ("add", "update"):
                    save(c, r["values"], "Из файла", r.get("target"))
        return dict(result, stamp=stamp, sheets=names, headers=headers)


def download(data, name, mime):
    return Response(
        data,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@app.get("/api/template")
def template():
    return download(
        exchange.export([], "xlsx"),
        "realty-template.xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.post("/api/export/{fmt}")
def export(
    fmt: Literal["csv", "xlsx", "card", "set", "compare", "research"], s: Selection
):
    with db() as c:
        rows = selection(c, s)
        if fmt in ["csv", "xlsx"]:
            return download(
                exchange.export(rows, fmt),
                "realty." + fmt,
                "text/csv"
                if fmt == "csv"
                else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        if len(rows) > 100:
            fail("Для PDF выберите до 100 объектов.")
        pics = {}
        if fmt in ("card", "set"):
            for x in rows[:25]:
                found = c.execute(
                    "select blob from photos where item=? and original is null order by id limit 1",
                    (x["id"],),
                ).fetchone()
                if found:
                    pics[x["id"]] = found[0]
        records = (
            [
                dict(x)
                for x in c.execute(
                    "select * from history where item=? and kind='research' order by id desc limit 25",
                    (s.ids[0],),
                )
            ]
            if fmt == "research"
            else []
        )
    return download(
        documents.render(rows, fmt, pics, records), fmt + ".pdf", "application/pdf"
    )


class Material(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=12000)


@app.post("/api/material/{i}/{kind}")
def material(i: int, kind: Literal["ad", "research"], v: Material):
    with db(True) as c:
        one(c, i)
        history(c, i, kind, v.label, v.body)
    return True


class Sources(BaseModel):
    urls: str = Field(default="", max_length=8000)
    text: str = Field(default="", max_length=12000)


@app.post("/api/sources/{i}")
def sources(i: int, v: Sources):
    with db() as c:
        city = one(c, i)["city"]
        index = {
            d["url"]: d
            for d in items(c)
            if d["url"] and d["id"] != i and not d["archived"]
        }
    result = []
    for url in dict.fromkeys(x.strip() for x in v.urls.splitlines() if x.strip()):
        link, label = providers.analyze_url(url)
        hit = index.get(link)
        if hit:
            result.append(
                f"{link} · {hit['source']} · {hit['city']} · {hit['area']} м² · {hit['price'] or 'цена не указана'}"
            )
        else:
            result.append(link + " · " + label + " · в базе нет, вставьте текст")
    if v.text.strip():
        from .evidence import LABELS

        facts, conflicts = providers.extract(v.text, city)
        names = {
            "sale": "Продажа",
            "rent": "Аренда",
            "apartment": "Квартира",
            "other": "Другой",
            "active": "Активно по тексту",
            "archived": "Снято по тексту",
        }
        result.append(
            "Извлечено из текста · требует проверки" if facts else "Недостаточно данных"
        )
        result.extend(
            f"{LABELS.get(k, k)} · {names.get(x, x)}" for k, x in facts.items()
        )
        result.extend("Противоречие · " + LABELS.get(k, k) for k in conflicts)
    return "\n".join(result) or "Недостаточно данных"


def addphoto(c, i, original, label, blob):
    _, mime = images.decode(blob)
    return c.execute(
        "insert into photos(item,original,label,mime,blob) values(?,?,?,?,?)",
        (i, original, label, mime, blob),
    ).lastrowid


def getphoto(c, p):
    x = c.execute("select * from photos where id=?", (p,)).fetchone()
    if not x:
        fail("Снимок не найден", 404)
    return x


@app.post("/api/photos/{i}")
def photo(i: int, file: UploadFile):
    with db(True) as c:
        one(c, i)
        return addphoto(c, i, None, "Оригинал", file.file.read())


@app.get("/api/photo/{p}")
def picture(p: int):
    with db() as c:
        x = getphoto(c, p)
        return Response(x["blob"], media_type=x["mime"])


@app.post("/api/edit/{p}")
def edit(p: int, params: dict):
    with db(True) as c:
        x = getphoto(c, p)
        if x["original"]:
            fail("Выберите оригинал")
        return addphoto(c, x["item"], p, "Коррекция", images.adjust(x["blob"], params))


class Invocation(BaseModel):
    name: str
    confirmed: Literal[True]
    prompt: str = Field(default="", max_length=5000)
    photo: int | None = None


@app.post("/api/invoke/{i}")
def invoke(i: int, v: Invocation):
    cfg = providers.config().get(v.name)
    if not cfg or not cfg["enabled"]:
        fail("Подключите провайдера и разрешите запросы в .env", 403)
    task = cfg["task"]
    with db(True) as c:
        d = one(c, i)
        if task == "search":
            content = providers.query(d)
        elif task == "text":
            content = v.prompt
        else:
            x = getphoto(c, v.photo)
            if x["item"] != i or x["original"]:
                fail("Выберите оригинал этого объекта")
            content = (
                images.adjust(
                    x["blob"],
                    dict(
                        light=100,
                        contrast=100,
                        quality=90,
                        width=1600,
                        auto=0,
                        temperature=0,
                    ),
                ),
                v.prompt,
            )
        raw_limit = os.getenv("REALTY_DAILY_CALLS") or "5"
        if not re.fullmatch(r"[0-9]{1,5}", raw_limit):
            fail("Проверьте дневной лимит в настройках")
        limit = int(raw_limit)
        if (
            c.execute(
                "select count(*) from ledger where substr(at,1,10)=?", (now()[:10],)
            ).fetchone()[0]
            >= limit
        ):
            fail("Достигнут дневной лимит запросов", 429)
        op = c.execute(
            "insert into ledger(at,task,provider,model,status) values(?,?,?,?,'В процессе')",
            (now(), task, v.name, cfg["model"]),
        ).lastrowid
    start = time.monotonic()
    meta = {}
    error = None
    try:
        result, meta = providers.call(v.name, content)
        with db(True) as c:
            one(c, i)
            if task == "image":
                result = images.mark_concept(result)
                result = addphoto(
                    c, i, v.photo, "ИИ-концепция · не фактическое состояние", result
                )
            else:
                history(
                    c,
                    i,
                    "research" if task == "search" else "ad",
                    v.name + " · " + cfg["model"],
                    result,
                )
    except Exception as e:
        import httpx

        error = (
            {
                401: "Проверьте авторизацию",
                403: "Провайдер отклонил доступ",
                429: "Исчерпана квота или превышена частота",
            }.get(e.response.status_code, "Ошибка провайдера")
            if isinstance(e, httpx.HTTPStatusError)
            else "Время ожидания истекло"
            if isinstance(e, httpx.TimeoutException)
            else "Не удалось получить проверенный ответ"
        )
    with db(True) as c:
        c.execute(
            "update ledger set status=?,ms=?,input=?,output=?,cost=? where id=?",
            (
                error or "Готово",
                round((time.monotonic() - start) * 1000),
                meta.get("input"),
                meta.get("output"),
                meta.get("cost"),
                op,
            ),
        )
    if error:
        fail(error + ". Повтора не было. Проверьте расходы у поставщика.", 502)
    return result


@app.get("/api/health")
def health():
    return {"realty": "workspace"}


app.mount(
    "/", StaticFiles(directory=ROOT / "frontend/dist", html=True, check_dir=False)
)
