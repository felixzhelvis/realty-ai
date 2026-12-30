import os

os.environ["REALTY_NO_ENV"] = "1"

from io import BytesIO
from pathlib import Path

import httpx
import openpyxl
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader

from realty import catalog, images, main, providers

sample = Path(__file__).resolve().parents[1] / "examples/realty_examples.xlsx"
card = dict(
    kind="Квартира",
    city="Коломна",
    area="40,0",
    deal="Продажа",
    price="4 000 000 ₽",
    uid="A",
)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB", tmp_path / "test.sqlite")
    for _, key, *_ in providers.ROUTES.values():
        monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("REALTY_ALLOW_API", raising=False)
    monkeypatch.setattr(httpx.Client, "stream", lambda *a, **k: pytest.fail("network"))
    with TestClient(
        main.app, base_url="http://127.0.0.1:8877", headers={"X-Realty": "1"}
    ) as c:
        yield c


def state(c):
    return c.get("/api/state").json()


def upload(c, data, filename="sample.csv", **params):
    return c.post("/api/import", files={"file": (filename, data)}, data=params)


def test_workbook(client):
    data = sample.read_bytes()
    r = upload(client, data, "example.xlsx").json()
    assert (
        len(r["mapping"]) == 26 and len(r["sheets"]) == 2 and r["counts"]["add"] == 25
    )
    assert not state(client)["items"]
    assert upload(client, data, "example.xlsx", confirm=r["stamp"]).is_success
    assert upload(client, data, "example.xlsx").json()["counts"]["skip"] == 25
    assert len(state(client)["items"]) == 25


def test_formula(client):
    book = openpyxl.load_workbook(sample)
    book.active["B2"] = "=1+1"
    buf = BytesIO()
    book.save(buf)
    assert upload(client, buf.getvalue(), "test.xlsx").json()["counts"]["error"] == 1


def test_csv_update(client):
    data = "ID;Тип;Город;Общая площадь;Тип сделки;Стоимость\nA;Квартира;Коломна;40,0;Продажа;5000000".encode(
        "cp1251"
    )
    stamp = upload(client, data).json()["stamp"]
    client.post("/api/items", json=card)
    assert upload(client, data, confirm=stamp).status_code == 409
    r = upload(client, data, strategy="update").json()
    assert r["rows"][0]["changes"] == ["Стоимость"]
    assert upload(client, data, confirm=r["stamp"], strategy="update").is_success
    assert state(client)["items"][0]["rate"] == 125000


@pytest.mark.parametrize(
    "change",
    [
        dict(price=-1),
        dict(area=0),
        dict(floor=4, floors=2),
        dict(city=""),
        dict(living=35, kitchen=8),
        dict(area="NaN"),
    ],
)
def test_validation(client, change):
    assert client.post("/api/items", json=card | change).status_code == 422


def test_metrics(client):
    for i, price in enumerate([4000000, 5000000, 9000000, None]):
        assert client.post(
            "/api/items", json=card | dict(price=price, uid=str(i))
        ).is_success
    s = client.post("/api/stats", json={"ids": [1, 2, 3, 4]}).json()
    assert (
        s["price"]["mean"] == 6000000
        and s["rate"]["median"] == 125000
        and s["price"]["n"] == 3
    )
    client.post("/api/items", json=card | dict(deal="Аренда"))
    assert client.post("/api/stats", json={"ids": [1, 5]}).status_code == 422
    assert sum(catalog.WEIGHTS.values()) == 100
    hits = client.get("/api/items/1").json()["similar"]
    assert hits[0]["id"] == 2 and hits[0]["why"] and len(hits) == 3
    client.post("/api/group/archive", json={"ids": [2]})
    assert len(client.get("/api/items/1").json()["similar"]) == 2


@pytest.mark.parametrize("fmt", ["csv", "xlsx", "card", "compare", "set", "research"])
def test_export(client, fmt):
    client.post("/api/items", json=card | dict(description="=1+1"))
    client.post("/api/items", json=card | dict(uid="B"))
    client.post("/api/material/1/research", json=dict(label="Проверка", body="Текст"))
    data = client.post(
        "/api/export/" + fmt, json={"ids": [1, 2] if fmt in ("compare", "set") else [1]}
    ).content
    if fmt == "csv":
        assert "'=1+1" in data.decode("utf-8-sig")
    elif fmt == "xlsx":
        assert openpyxl.load_workbook(BytesIO(data)).active["U2"].value == "'=1+1"
    else:
        assert any(
            "о" in page.extract_text() for page in PdfReader(BytesIO(data)).pages
        )


@pytest.mark.parametrize(
    "url",
    [
        "http://example.org",
        "https://127.0.0.1",
        "https://[::1]",
        "file:///tmp",
        "https://example.org:9000",
        "https://x.local",
        "https://u:p@example.org",
    ],
)
def test_urls(client, url):
    client.post("/api/items", json=card)
    assert client.post("/api/sources/1", json={"urls": url}).status_code == 422


def test_offline(client):
    assert all(not x["enabled"] for x in state(client)["providers"].values())
    assert (
        client.post(
            "/api/items", json=card, headers={"Origin": "https://example.org"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/invoke/1", json=dict(name="Tavily", confirmed=True)
        ).status_code
        == 403
    )
    assert not state(client)["ops"]


def test_provider(client, monkeypatch):
    client.post("/api/items", json=card)
    value = os.urandom(16).hex()
    monkeypatch.setenv("TAVILY_API_KEY", value)
    monkeypatch.setenv("REALTY_ALLOW_API", "1")
    monkeypatch.setenv("REALTY_DAILY_CALLS", "2")
    payload = dict(name="Tavily", confirmed=True)

    def timeout(*args):
        raise httpx.ReadTimeout(value)

    monkeypatch.setattr(providers, "call", timeout)
    r = client.post("/api/invoke/1", json=payload)
    assert r.status_code == 502 and value not in r.text
    monkeypatch.setattr(providers, "call", lambda *a: ("Нет данных", {"input": 5}))
    assert client.post("/api/invoke/1", json=payload).is_success
    assert client.post("/api/invoke/1", json=payload).status_code == 429
    result = state(client)
    assert (
        value not in str(result)
        and result["ops"][0]["cost"] is None
        and result["ops"][0]["input"] == 5
    )


def test_photo(client):
    client.post("/api/items", json=card)
    buf = BytesIO()
    Image.new("RGB", (500, 400), "red").save(buf, "PNG")
    original = buf.getvalue()
    assert client.post("/api/photos/1", files={"file": ("a.png", original)}).is_success
    assert client.post(
        "/api/edit/1",
        json=dict(
            light=110, contrast=100, width=320, quality=80, auto=0, temperature=10
        ),
    ).is_success
    assert client.get("/api/photo/1").content == original
    assert images.decode(client.get("/api/photo/2").content)[0].width == 320
    assert images.decode(images.mark_concept(original))[0].getpixel((0, 390))[0] < 60


def test_district(client):
    for i, city in enumerate(["Коломна", "Дмитров"]):
        client.post(
            "/api/items", json=card | dict(city=city, uid=str(i), district="Центр")
        )
    assert "Район" not in client.get("/api/items/1").json()["similar"][0]["why"]


def test_search_adapter(monkeypatch):
    from contextlib import contextmanager

    @contextmanager
    def stream(self, method, url, **kwargs):
        assert method == "POST" and url == "https://api.tavily.com/search"
        yield httpx.Response(
            200,
            request=httpx.Request(method, url),
            json={
                "results": [
                    {"url": "https://example.org/category"},
                    {
                        "url": "https://example.org/123456?a=b",
                        "content": "Общая площадь 45 м²",
                    },
                    {
                        "url": "https://example.org/123456?ref=ads",
                        "content": "Общая площадь 45 м²",
                    },
                    {"url": "http://localhost"},
                ]
            },
        )

    monkeypatch.setattr(httpx.Client, "stream", stream)
    monkeypatch.setenv("TAVILY_API_KEY", os.urandom(16).hex())
    result, meta = providers.call("Tavily", "квартира")
    assert result.startswith("Кандидат") and result.count("123456") == 1
    assert "localhost" not in result and "?" not in result and meta == {}
