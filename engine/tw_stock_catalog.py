#!/usr/bin/env python3
"""Cloud-Ready Taiwan Stock Catalog Resolver (TWSE Listed + TPEx OTC).

Designed for read-only / ephemeral cloud containers (Hugging Face Spaces):
- Instant startup from bundled public snapshot (data/tw_catalog_snapshot.json)
- Optional live refresh from official TWSE & TPEx OpenAPI cached in /tmp (24h TTL)
- Resolves ticker codes ('2330', '2317.TW') OR Chinese company names ('台積電', '鴻海')
- Zero personal data, zero local filesystem assumptions outside tempfile.gettempdir()
"""
from __future__ import annotations

import datetime
import json
import os
import re
import ssl
import tempfile
import time
import urllib.request

PACKAGE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAPSHOT_PATH = os.path.join(PACKAGE_ROOT, "data", "tw_catalog_snapshot.json")
DEFAULT_CACHE_DIR = os.path.join(tempfile.gettempdir(), "tw_key_price_cache")
CATALOG_TTL_SECONDS = 24 * 3600

TWSE_OPENAPI_URL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_AVG_ALL"
TPEX_OPENAPI_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes"

# Neutral Taiwan market benchmark stocks & ETFs for quick-pick buttons
FEATURED_BENCHMARKS: tuple[dict[str, str], ...] = (
    {"ticker": "2330", "name": "台積電", "market": "TWSE"},
    {"ticker": "2317", "name": "鴻海", "market": "TWSE"},
    {"ticker": "2454", "name": "聯發科", "market": "TWSE"},
    {"ticker": "2308", "name": "台達電", "market": "TWSE"},
    {"ticker": "2382", "name": "廣達", "market": "TWSE"},
    {"ticker": "2881", "name": "富邦金", "market": "TWSE"},
    {"ticker": "0050", "name": "元大台灣50", "market": "TWSE"},
    {"ticker": "0056", "name": "元大高股息", "market": "TWSE"},
)


def _create_ssl_context() -> ssl.SSLContext:
    """Create verified TLS context compatible with Taiwan TWCA/TWSE/TPEx certs on Python 3.13+."""
    ctx = ssl.create_default_context()
    ctx.verify_flags &= ~getattr(ssl, "VERIFY_X509_STRICT", 0)
    return ctx


def _is_stock_or_etf_code(code: str) -> bool:
    """Accept 4-digit TW stocks (e.g. 2330) and ETFs (0050, 00878, 00631L), excluding warrants."""
    if re.match(r"^[1-9][0-9]{3}$", code):
        return True
    if re.match(r"^00[0-9]{2,4}[A-Z]?$", code):
        return True
    return False


def _http_get_json(url: str, timeout: int = 8):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) TWKeyPriceApp/1.0",
            "Accept": "application/json",
        },
    )
    ctx = _create_ssl_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        raw = resp.read().decode("utf-8-sig", errors="replace")
        return json.loads(raw)


def _with_yahoo_symbol(entry: dict[str, str]) -> dict[str, str]:
    tk = str(entry.get("ticker") or "").strip().upper()
    mkt = "OTC" if str(entry.get("market") or "").upper() == "OTC" else "TWSE"
    suffix = ".TWO" if mkt == "OTC" else ".TW"
    return {
        "ticker": tk,
        "name": str(entry.get("name") or tk).strip(),
        "market": mkt,
        "yahooSymbol": f"{tk}{suffix}",
    }


def _load_bundled_snapshot() -> list[dict[str, str]]:
    if os.path.isfile(SNAPSHOT_PATH):
        try:
            with open(SNAPSHOT_PATH, encoding="utf-8-sig") as fh:
                payload = json.load(fh)
            items = payload.get("items")
            if isinstance(items, list) and len(items) >= 30:
                return [_with_yahoo_symbol(x) for x in items if isinstance(x, dict) and x.get("ticker")]
        except Exception:
            pass
    return [_with_yahoo_symbol(x) for x in FEATURED_BENCHMARKS]


def _fetch_live_catalog(base_items: list[dict[str, str]]) -> list[dict[str, str]] | None:
    merged: dict[str, dict[str, str]] = {x["ticker"]: dict(x) for x in base_items}
    fetched_any = False

    try:
        twse_rows = _http_get_json(TWSE_OPENAPI_URL, timeout=8)
        if isinstance(twse_rows, list) and len(twse_rows) >= 100:
            fetched_any = True
            for row in twse_rows:
                if not isinstance(row, dict):
                    continue
                code = str(row.get("Code") or "").strip().upper()
                name = str(row.get("Name") or "").strip()
                if code and name and _is_stock_or_etf_code(code):
                    merged[code] = _with_yahoo_symbol({"ticker": code, "name": name, "market": "TWSE"})
    except Exception:
        pass

    try:
        tpex_rows = _http_get_json(TPEX_OPENAPI_URL, timeout=8)
        if isinstance(tpex_rows, list) and len(tpex_rows) >= 100:
            fetched_any = True
            for row in tpex_rows:
                if not isinstance(row, dict):
                    continue
                code = str(row.get("SecuritiesCompanyCode") or "").strip().upper()
                name = str(row.get("CompanyName") or "").strip()
                if code and name and _is_stock_or_etf_code(code):
                    merged[code] = _with_yahoo_symbol({"ticker": code, "name": name, "market": "OTC"})
    except Exception:
        pass

    if not fetched_any:
        return None
    return sorted(merged.values(), key=lambda x: x["ticker"])


def load_catalog(
    cache_dir: str | None = None,
    allow_network: bool = False,
    force_refresh: bool = False,
) -> list[dict[str, str]]:
    """Load Taiwan stock catalog.

    Defaults to allow_network=False for instant cloud cold-starts using the bundled
    official TWSE/TPEx snapshot; pass allow_network=True to refresh live from exchanges.
    """
    cdir = cache_dir or DEFAULT_CACHE_DIR
    cache_path = os.path.join(cdir, "tw_catalog.json")

    if not force_refresh and os.path.isfile(cache_path):
        try:
            with open(cache_path, encoding="utf-8-sig") as fh:
                cached = json.load(fh)
            fetched_ts = float(cached.get("fetchedAtEpoch") or 0)
            items = cached.get("items")
            if isinstance(items, list) and len(items) >= 100 and (time.time() - fetched_ts) < CATALOG_TTL_SECONDS:
                return items
        except Exception:
            pass

    bundled = _load_bundled_snapshot()

    if allow_network:
        live = _fetch_live_catalog(bundled)
        if live and len(live) >= len(bundled):
            try:
                os.makedirs(cdir, exist_ok=True)
                with open(cache_path, "w", encoding="utf-8", newline="\n") as fh:
                    json.dump(
                        {
                            "fetchedAt": datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="seconds"),
                            "fetchedAtEpoch": time.time(),
                            "count": len(live),
                            "items": live,
                        },
                        fh,
                        ensure_ascii=False,
                    )
            except OSError:
                pass
            return live

    return bundled


def search_stocks(
    query: str,
    limit: int = 12,
    cache_dir: str | None = None,
    allow_network: bool = False,
) -> list[dict[str, str]]:
    q = str(query or "").strip()
    catalog = load_catalog(cache_dir=cache_dir, allow_network=allow_network)
    if not q:
        featured_set = {x["ticker"] for x in FEATURED_BENCHMARKS}
        return [x for x in catalog if x["ticker"] in featured_set][:limit]

    q_clean = re.sub(r"\.(TW|TWO)$", "", q, flags=re.I).strip()
    q_up = q_clean.upper()

    exact_ticker = []
    exact_name = []
    prefix_match = []
    contains_match = []
    for item in catalog:
        tk = item["ticker"]
        nm = item["name"]
        if tk == q_up:
            exact_ticker.append(item)
        elif nm == q_clean:
            exact_name.append(item)
        elif tk.startswith(q_up) or nm.startswith(q_clean):
            prefix_match.append(item)
        elif q_up in tk or q_clean in nm:
            contains_match.append(item)

    return (exact_ticker + exact_name + prefix_match + contains_match)[:limit]


def resolve_stock(
    query: str,
    cache_dir: str | None = None,
    allow_network: bool = False,
) -> dict[str, str]:
    raw = str(query or "").strip()
    if not raw:
        raise ValueError("請輸入台股股號或公司簡稱（例如：2330、台積電、2317、鴻海）")

    explicit_market = None
    if re.search(r"\.TWO$", raw, flags=re.I):
        explicit_market = "OTC"
    elif re.search(r"\.TW$", raw, flags=re.I):
        explicit_market = "TWSE"

    cleaned = re.sub(r"\.(TW|TWO)$", "", raw, flags=re.I).strip()
    code_m = re.search(r"\b([0-9]{4,6}[A-Z]?)\b", cleaned.upper())
    lookup_key = code_m.group(1) if code_m else cleaned

    matches = search_stocks(lookup_key, limit=5, cache_dir=cache_dir, allow_network=allow_network)
    if matches:
        chosen = dict(matches[0])
        if explicit_market:
            chosen["market"] = explicit_market
            chosen["yahooSymbol"] = f"{chosen['ticker']}{'.TWO' if explicit_market == 'OTC' else '.TW'}"
        return chosen

    if re.match(r"^[0-9]{4,6}[A-Z]?$", lookup_key):
        mkt = explicit_market or "TWSE"
        return _with_yahoo_symbol({"ticker": lookup_key, "name": lookup_key, "market": mkt})

    raise ValueError(f"找不到符合「{raw}」的台股代號或公司名稱，請改輸入 4 碼台股股號（如 2330、2317）。")
