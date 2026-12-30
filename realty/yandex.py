"""Pure Yandex Search API v2 sync-XML codec for search-v2.

No credentials lookup, HTTP, persistence, LLM or page retrieval. The caller
owns consent, bounded transport, billing, and in-memory evidence extraction.
API: https://yandex.cloud/ru/docs/search-api/api-ref/WebSearch/search
Concept: https://yandex.cloud/ru/docs/search-api/concepts/web-search
XML errors: https://aistudio.yandex.ru/ru/docs/search-api/reference/error-codes
"""

from __future__ import annotations

import base64
import binascii
import io
import ipaddress
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime
from urllib.parse import urlsplit, urlunsplit

from fastapi import HTTPException

ENDPOINT = "/v2/web/search"
MAX_PAGE = 2  # zero-indexed; no more than 3 pages, caller budgets each request.
MAX_RESULTS = 10
MAX_B64 = 6_000_000
MAX_XML = 4_000_000
MAX_NODES = 20_000
MAX_DEPTH = 64
SITE_DOMAINS = frozenset(
    {"avito.ru", "cian.ru", "domclick.ru", "vladis.ru", "realty.yandex.ru", "m2.ru"}
)
BAD_RESPONSE = (
    "Yandex Search API вернул неверный формат XML. Автоматического повтора не будет."
)


def _query_text(query: str) -> str:
    """Accept only internally constructed plain keywords and one allowed site operator.

    The caller must additionally build these keywords from public structured
    property filters, never from free text, notes or private addresses.
    """
    if not isinstance(query, str) or not query.strip() or len(query) > 400:
        raise HTTPException(422, "Некорректная длина поискового запроса.")
    if any(ord(c) < 32 or ord(c) == 127 for c in query):
        raise HTTPException(422, "Некорректные символы поискового запроса.")
    sites = list(re.finditer(r"(?<!\S)site:([^\s]+)", query, flags=re.I))
    if len(sites) > 1:
        raise HTTPException(422, "Допустим только один разрешённый домен на запрос.")
    plain = query
    if sites:
        match = sites[0]
        if match.group(1).lower() not in SITE_DOMAINS:
            raise HTTPException(422, "Домен поиска не входит в разрешённый список.")
        plain = query[: match.start()] + query[match.end() :]
    # No extra Yandex operators, URLs, email addresses, or special syntax.
    # Decimal points are needed for area; a dot between letters is not.
    if (
        not plain.strip()
        or not re.fullmatch(r"[a-zA-Zа-яА-ЯёЁ0-9²₽ .,'\-–—«»\"]+", plain)
        or re.search(r"[^\W\d_]\.[^\W\d_]", plain)
    ):
        raise HTTPException(
            422, "Некорректная синтаксическая структура поискового запроса."
        )
    if plain.count('"') % 2:
        raise HTTPException(422, "Незакрытые кавычки поискового запроса.")
    return " ".join(query.split())


def build_payload(
    query: str, folder_id: str, *, page: int = 0, max_results: int = MAX_RESULTS
) -> dict:
    q = _query_text(query)
    if not isinstance(folder_id, str) or not re.fullmatch(
        r"[a-zA-Z0-9_-]{1,100}", folder_id
    ):
        raise HTTPException(400, "Не настроен каталог Yandex Search API.")
    if type(page) is not int or not 0 <= page <= MAX_PAGE:
        raise HTTPException(422, "Допустимы страницы поиска 0–2.")
    if type(max_results) is not int or not 1 <= max_results <= MAX_RESULTS:
        raise HTTPException(422, "Допустимо не более 10 результатов на страницу.")
    # Flat groups are essential: deep grouping could hide many independent
    # apartments behind a single source domain. No GenSearch/SmartSnippet flags.
    return {
        "query": {
            "searchType": "SEARCH_TYPE_RU",
            "queryText": q,
            "page": str(page),
            "familyMode": "FAMILY_MODE_MODERATE",
            "fixTypoMode": "FIX_TYPO_MODE_OFF",
        },
        "groupSpec": {
            "groupMode": "GROUP_MODE_FLAT",
            "groupsOnPage": str(max_results),
            "docsInGroup": "1",
        },
        "maxPassages": "2",
        "region": "225",
        "l10n": "LOCALIZATION_RU",
        "folderId": folder_id,
        "responseFormat": "FORMAT_XML",
    }


def _fail_xml() -> HTTPException:
    return HTTPException(502, BAD_RESPONSE)


def _xml_tree(data: dict) -> ET.Element:
    if not isinstance(data, dict):
        raise _fail_xml()
    raw = data.get("rawData")
    if not isinstance(raw, str) or not raw or len(raw) > MAX_B64:
        raise _fail_xml()
    try:
        xml = base64.b64decode(raw, validate=True)
        if not xml or len(xml) > MAX_XML:
            raise ValueError
        text = xml.decode("utf-8-sig")
        # Decode UTF-8 before screening to prevent UTF-16/NUL signature bypass.
        # Reject DTD/ENTITY declarations entirely; built-in XML entities are OK.
        if "\x00" in text or re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", text, re.I):
            raise ValueError
        enc = re.match(
            r'^\s*<\?xml\s+[^?]*?encoding\s*=\s*[\'"]([^\'"]+)[\'"]', text, re.I
        )
        if enc and enc.group(1).lower() not in ("utf-8", "utf8"):
            raise ValueError
        parser = ET.iterparse(io.StringIO(text), events=("start", "end"))
        depth = nodes = 0
        for event, _element in parser:
            if event == "start":
                depth += 1
                nodes += 1
                if depth > MAX_DEPTH or nodes > MAX_NODES:
                    raise ValueError
            else:
                depth -= 1
        root = parser.root
        if _tag(root) != "yandexsearch":
            raise ValueError
        return root
    except (
        ValueError,
        TypeError,
        UnicodeError,
        ET.ParseError,
        binascii.Error,
        RecursionError,
    ):
        raise _fail_xml() from None


def _tag(node) -> str:
    return node.tag.rsplit("}", 1)[-1] if isinstance(node.tag, str) else ""


def _children(node, tag):
    return [child for child in node if _tag(child) == tag]


def _first(node, tag):
    return next((child for child in node if _tag(child) == tag), None)


def _txt(node, tag, *, limit=2500):
    element = _first(node, tag)
    if element is None:
        return ""
    return "".join(element.itertext()).strip()[:limit]


def _url(value):
    """Output public-looking HTTP(S) references only; no DNS resolution or fetch.

    Returned out-of-scope search hits are classified by the caller, which must
    separately enforce known listing-domain/path allowlists before extraction.
    """
    if not value or len(value) > 2048 or re.search(r'[\s\x00-\x1f\x7f\\<>"\']', value):
        return None
    try:
        parts = urlsplit(value)
        host = (parts.hostname or "").rstrip(".")
        if (
            parts.scheme not in ("http", "https")
            or parts.username is not None
            or "." not in host
            or parts.port not in (None, 80, 443)
            or "%" in host
            or ".." in host
            or host.endswith((".local", ".internal", ".localhost", ".lan", ".home"))
        ):
            return None
        try:
            if not ipaddress.ip_address(host).is_global:
                return None
        except ValueError:
            if not host.split(".")[-1][0].isalpha():
                return None
            ascii_host = host.encode("idna").decode("ascii")
            if not re.fullmatch(
                r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?",
                ascii_host,
            ):
                return None
        return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))
    except (ValueError, IndexError, UnicodeError):
        return None


def _date(value):
    """Normalize documented/seen date syntax without inventing timezone."""
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s or len(s) > 40:
        return None
    try:
        if re.fullmatch(r"\d{8}", s):
            return datetime.strptime(s, "%Y%m%d").date().isoformat()
        if re.fullmatch(r"\d{8}T\d{6}(?:Z|[+-]\d{4})?", s):
            if s.endswith("Z"):
                return datetime.strptime(s, "%Y%m%dT%H%M%SZ").isoformat() + "Z"
            return datetime.strptime(
                s, "%Y%m%dT%H%M%S%z" if len(s) > 15 else "%Y%m%dT%H%M%S"
            ).isoformat()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            return date.fromisoformat(s).isoformat()
        if re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})?",
            s,
        ):
            return datetime.fromisoformat(s.replace("Z", "+00:00")).isoformat()
    except ValueError:
        pass
    return None


def _xml_error(code: str):
    # Code 15 is explicitly "no results", not a transport failure.
    if code == "15":
        return {"hits": [], "received": 0}
    if code in ("31", "33", "42"):
        raise HTTPException(
            403, "Yandex Search API отклонил доступ к поиску. Проверьте конфигурацию."
        )
    if code in ("32", "55"):
        raise HTTPException(
            429,
            "Yandex Search API сообщил об ограничении квоты или частоты. Автоповтора нет.",
        )
    if code == "100":
        raise HTTPException(
            403,
            "Yandex Search API потребовал дополнительную проверку. Поиск остановлен.",
        )
    # Never include upstream XML error text (may contain secrets or user data).
    raise HTTPException(
        502, "Yandex Search API отклонил запрос. Автоматического повтора не будет."
    )


def parse_response(data: dict, *, query: str, retrieved_at: str) -> dict:
    """Decode one sync XML page; return evidence in memory, never verified prices.

    'received' counts all document nodes including unusable URLs and duplicates;
    the caller owns cross-provider deduplication and listing validation.
    Optional published_at is only for explicit publication dates. The XML
    modtime tag is a source modification date, NOT an advertised publication
    date, so we expose it separately when possible.
    """
    q = _query_text(query)
    if not _date(retrieved_at):
        raise HTTPException(422, "Некорректная дата получения поискового ответа.")
    root = _xml_tree(data)
    response = _children(root, "response")
    if len(response) != 1:
        raise _fail_xml()
    response = response[0]
    errors = [node for node in response.iter() if _tag(node) == "error"]
    docs = []
    results = _children(response, "results")
    if len(results) > 1:
        raise _fail_xml()
    if results:
        # Yandex structured XML: response/results/grouping/group/doc.
        for grouping in _children(results[0], "grouping"):
            for group in _children(grouping, "group"):
                docs.extend(_children(group, "doc"))
    if sum(_tag(node) == "doc" for node in response.iter()) != len(docs):
        raise _fail_xml()
    if errors:
        if len(errors) != 1 or docs:
            raise _fail_xml()
        return _xml_error(errors[0].get("code", ""))
    if not results:
        # Optional search fields: explicit zero found is also a valid empty result.
        found = _txt(response, "found", limit=20)
        if found == "0":
            return {"hits": [], "received": 0}
        raise _fail_xml()
    if len(docs) > MAX_RESULTS:
        raise _fail_xml()
    hits = []
    for doc in docs:
        value = _txt(doc, "url", limit=2049)
        url = _url(value)
        if url is None:
            continue
        title = _txt(doc, "title", limit=250) or urlsplit(url).hostname or ""
        passages = _first(doc, "passages")
        raw = (
            " ".join(
                "".join(p.itertext()).strip()
                for p in _children(passages, "passage")[:4]
            )
            if passages is not None
            else ""
        )
        snippet = (
            raw
            or _txt(doc, "snippet", limit=5000)
            or _txt(doc, "description", limit=5000)
        )[:5000]
        hit = {
            "provider": "yandexsearch",
            "query": q,
            "title": title,
            "url": url,
            "snippet": snippet,
            "retrieved_at": retrieved_at,
            "score": None,
        }
        published = next(
            (
                d
                for tag in ("pubdate", "published_at", "published", "publicationDate")
                if (d := _date(_txt(doc, tag, limit=41)))
            ),
            None,
        )
        modified = _date(_txt(doc, "modtime", limit=41))
        if published:
            hit["published_at"] = published
        if modified:
            hit["source_modified_at"] = modified
        hits.append(hit)
    return {"hits": hits, "received": len(docs)}
