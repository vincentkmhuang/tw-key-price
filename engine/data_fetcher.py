#!/usr/bin/env python3
"""Cloud-Resilient Taiwan Stock Daily OHLCV Fetcher (100% Free Public Sources).

Designed specifically for shared-IP cloud environments (Hugging Face Spaces / Streamlit):
  Layer 1: yfinance (curl_cffi browser TLS impersonation -> Adjusted OHLCV)
  Layer 2: Yahoo Finance direct Chart API (query1 + query2 rotation -> Adjusted OHLCV)
  Layer 3: FinMind Free Public REST API (TaiwanStockPrice, 1-shot 2Y fetch for TWSE & OTC;
           300 req/hr free, or 600 req/hr if optional FINMIND_TOKEN env secret is set)
  Layer 4: Official TWSE / TPEx monthly endpoints (last-resort fallback)
  Emergency: Serve expired /tmp cache if all live sources are temporarily rate-limited

All disk caching uses tempfile.gettempdir() so non-root / read-only app containers work cleanly.
"""
from __future__ import annotations

import datetime
import json
import os
import random
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

from engine.tw_stock_catalog import DEFAULT_CACHE_DIR, resolve_stock

TAIPEI_TZ = datetime.timezone(datetime.timedelta(hours=8))
OHLCV_TTL_SECONDS = 4 * 3600  # 4-hour ephemeral disk cache in cloud

_USER_AGENTS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
)


def _create_ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    ctx.verify_flags &= ~getattr(ssl, "VERIFY_X509_STRICT", 0)
    return ctx


def _http_get_json(url: str, timeout: int = 12, extra_headers: dict[str, str] | None = None):
    headers = {
        "User-Agent": random.choice(_USER_AGENTS),
        "Accept": "application/json,text/plain,*/*",
        "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers)
    ctx = _create_ssl_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        raw = resp.read().decode("utf-8-sig", errors="replace")
        return json.loads(raw)


def _fetch_yfinance_ohlcv(symbol: str, period: str = "2y") -> list[dict]:
    """Layer 1: Fetch adjusted OHLCV via yfinance (uses curl_cffi TLS impersonation in cloud)."""
    try:
        import yfinance as yf  # type: ignore
    except ImportError as exc:
        raise RuntimeError("yfinance not installed") from exc

    tk = yf.Ticker(symbol)
    df = tk.history(period=period, interval="1d", auto_adjust=True, actions=False)
    if df is None or getattr(df, "empty", True):
        raise RuntimeError(f"yfinance returned empty dataframe for {symbol}")

    bars: list[dict] = []
    seen_dates: set[str] = set()
    for idx, row in df.iterrows():
        try:
            dt = idx.strftime("%Y-%m-%d")
        except Exception:
            dt = str(idx)[:10]
        if dt in seen_dates:
            continue
        o = row.get("Open")
        h = row.get("High")
        l = row.get("Low")
        c = row.get("Close")
        v = row.get("Volume")
        if any(x is None for x in (o, h, l, c)):
            continue
        try:
            fo, fh, fl, fc = float(o), float(h), float(l), float(c)
            fv = int(float(v or 0))
        except (TypeError, ValueError):
            continue
        if fc <= 0 or fo <= 0 or fh <= 0 or fl <= 0:
            continue
        if any(x != x for x in (fo, fh, fl, fc)):  # NaN guard
            continue
        seen_dates.add(dt)
        ro, rh, rl, rc = round(fo, 2), round(fh, 2), round(fl, 2), round(fc, 2)
        rh = max(rh, ro, rc)
        rl = min(rl, ro, rc)
        bars.append({
            "date": dt,
            "open": ro,
            "high": rh,
            "low": rl,
            "close": rc,
            "rawClose": rc,
            "volume": max(0, fv),
        })

    bars.sort(key=lambda x: x["date"])
    if len(bars) < 30:
        raise RuntimeError(f"Insufficient daily bars from yfinance for {symbol} ({len(bars)} bars)")
    return bars


def _fetch_yahoo_chart_ohlcv(symbol: str, range_str: str = "2y") -> list[dict]:
    """Layer 2: Direct Yahoo Chart API with query1/query2 rotation."""
    encoded = urllib.parse.quote(symbol, safe="")
    hosts = ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]
    random.shuffle(hosts)

    last_err: Exception | None = None
    data = None
    for host in hosts:
        url = f"https://{host}/v8/finance/chart/{encoded}?range={range_str}&interval=1d&events=div%2Csplit"
        try:
            data = _http_get_json(url, timeout=12)
            break
        except Exception as exc:
            last_err = exc
            time.sleep(0.35)
    if data is None:
        raise RuntimeError(f"Yahoo Chart API failed for {symbol}: {last_err}")

    chart = data.get("chart") or {}
    if chart.get("error"):
        raise RuntimeError(f"Yahoo Finance error for {symbol}: {chart['error']}")
    results = chart.get("result") or []
    if not results:
        raise RuntimeError(f"Yahoo Finance returned empty result for {symbol}")
    res0 = results[0]
    timestamps = res0.get("timestamp") or []
    ind = res0.get("indicators") or {}
    quote = (ind.get("quote") or [{}])[0]
    adj_arr = ((ind.get("adjclose") or [{}])[0]).get("adjclose") or []

    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    volumes = quote.get("volume") or []

    bars: list[dict] = []
    seen_dates: set[str] = set()
    for i, ts in enumerate(timestamps):
        if ts is None or i >= len(closes):
            continue
        o = opens[i] if i < len(opens) else None
        h = highs[i] if i < len(highs) else None
        l = lows[i] if i < len(lows) else None
        c = closes[i]
        v = volumes[i] if i < len(volumes) else 0
        if c is None or o is None or h is None or l is None or c <= 0:
            continue
        adj_c = adj_arr[i] if (i < len(adj_arr) and adj_arr[i] is not None and adj_arr[i] > 0) else c
        factor = float(adj_c) / float(c) if float(c) > 0 else 1.0
        if factor <= 0.1 or factor >= 10.0:
            factor = 1.0
        dt = datetime.datetime.fromtimestamp(int(ts), tz=TAIPEI_TZ).strftime("%Y-%m-%d")
        if dt in seen_dates:
            continue
        seen_dates.add(dt)
        adj_o = round(float(o) * factor, 2)
        adj_h = round(float(h) * factor, 2)
        adj_l = round(float(l) * factor, 2)
        adj_cl = round(float(c) * factor, 2)
        adj_h = max(adj_h, adj_o, adj_cl)
        adj_l = min(adj_l, adj_o, adj_cl)
        bars.append({
            "date": dt,
            "open": adj_o,
            "high": adj_h,
            "low": adj_l,
            "close": adj_cl,
            "rawClose": round(float(c), 2),
            "volume": int(v or 0),
        })

    bars.sort(key=lambda x: x["date"])
    if len(bars) < 30:
        raise RuntimeError(f"Insufficient daily bars from Yahoo Chart for {symbol} ({len(bars)} bars)")
    return bars


def _fetch_finmind_ohlcv(ticker: str, days_back: int = 730) -> list[dict]:
    """Layer 3: FinMind Free Public API (TaiwanStockPrice) — single-request TWSE & OTC OHLCV.

    Works reliably from overseas cloud IPs without Yahoo 429 rate-limiting.
    Reads optional FINMIND_TOKEN from environment (HF Space Secrets) to raise quota 300 -> 600 req/hr.
    """
    start_date = (datetime.datetime.now(TAIPEI_TZ).date() - datetime.timedelta(days=days_back)).isoformat()
    params = urllib.parse.urlencode({
        "dataset": "TaiwanStockPrice",
        "data_id": ticker,
        "start_date": start_date,
    })
    url = f"https://api.finmindtrade.com/api/v4/data?{params}"
    token = (os.environ.get("FINMIND_TOKEN") or "").strip()
    extra_headers = {"Authorization": f"Bearer {token}"} if token else None

    payload = _http_get_json(url, timeout=15, extra_headers=extra_headers)
    if payload.get("status") not in (200, "200", None) and payload.get("msg") != "success":
        raise RuntimeError(f"FinMind API error: {payload.get('msg') or payload.get('status')}")

    rows = payload.get("data") or []
    if not isinstance(rows, list):
        raise RuntimeError("FinMind returned malformed data")

    bars: list[dict] = []
    seen_dates: set[str] = set()
    for r in rows:
        if not isinstance(r, dict):
            continue
        dt = str(r.get("date") or "").strip()
        if not dt or dt in seen_dates:
            continue
        try:
            o = float(r["open"])
            h = float(r["max"])
            l = float(r["min"])
            c = float(r["close"])
            v = int(float(r.get("Trading_Volume") or 0))
        except (KeyError, TypeError, ValueError):
            continue
        if c <= 0 or o <= 0 or h <= 0 or l <= 0:
            continue
        seen_dates.add(dt)
        ro, rh, rl, rc = round(o, 2), round(h, 2), round(l, 2), round(c, 2)
        rh = max(rh, ro, rc)
        rl = min(rl, ro, rc)
        bars.append({
            "date": dt,
            "open": ro,
            "high": rh,
            "low": rl,
            "close": rc,
            "rawClose": rc,
            "volume": max(0, v),
        })

    bars.sort(key=lambda x: x["date"])
    if len(bars) < 30:
        raise RuntimeError(f"FinMind returned insufficient bars ({len(bars)}) for {ticker}")
    return bars


def _parse_roc_date(roc_str: str) -> str | None:
    parts = str(roc_str or "").strip().replace("-", "/").split("/")
    if len(parts) != 3:
        return None
    try:
        y = int(parts[0])
        if y < 1900:
            y += 1911
        m = int(parts[1])
        d = int(parts[2])
        return f"{y:04d}-{m:02d}-{d:02d}"
    except ValueError:
        return None


def _clean_num(val) -> float | None:
    s = str(val or "").replace(",", "").strip()
    if not s or s in ("--", "-", "X0.00"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _month_starts(months_back: int = 14) -> list[datetime.date]:
    now = datetime.datetime.now(TAIPEI_TZ).date()
    y, m = now.year, now.month
    out = []
    for _ in range(months_back):
        out.append(datetime.date(y, m, 1))
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    out.reverse()
    return out


def _fetch_twse_fallback(ticker: str, months_back: int = 14) -> list[dict]:
    bars: list[dict] = []
    seen: set[str] = set()
    for md in _month_starts(months_back):
        url = f"https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY?date={md.strftime('%Y%m%d')}&stockNo={urllib.parse.quote(ticker)}&response=json"
        try:
            payload = _http_get_json(url, timeout=10)
            for row in (payload.get("data") or []):
                if not isinstance(row, list) or len(row) < 7:
                    continue
                dt = _parse_roc_date(row[0])
                vol = _clean_num(row[1])
                o = _clean_num(row[3])
                h = _clean_num(row[4])
                l = _clean_num(row[5])
                c = _clean_num(row[6])
                if not dt or dt in seen or None in (o, h, l, c) or c <= 0:
                    continue
                seen.add(dt)
                bars.append({
                    "date": dt,
                    "open": round(o, 2),
                    "high": round(h, 2),
                    "low": round(l, 2),
                    "close": round(c, 2),
                    "rawClose": round(c, 2),
                    "volume": int(vol or 0),
                })
        except Exception:
            continue
        time.sleep(0.2)
    bars.sort(key=lambda x: x["date"])
    if len(bars) < 30:
        raise RuntimeError(f"TWSE fallback returned insufficient bars ({len(bars)}) for {ticker}")
    return bars


def _fetch_tpex_fallback(ticker: str, months_back: int = 14) -> list[dict]:
    bars: list[dict] = []
    seen: set[str] = set()
    for md in _month_starts(months_back):
        url = f"https://www.tpex.org.tw/www/zh-tw/afterTrading/tradingStock?date={md.strftime('%Y/%m/%d')}&code={urllib.parse.quote(ticker)}&response=json"
        try:
            payload = _http_get_json(url, timeout=10)
            tables = payload.get("tables") or []
            rows = (tables[0].get("data") if tables and isinstance(tables[0], dict) else None) or payload.get("aaData") or []
            for row in rows:
                if not isinstance(row, list) or len(row) < 7:
                    continue
                dt = _parse_roc_date(row[0])
                vol_lots = _clean_num(row[1])  # TPEx reports in thousand shares (張)
                o = _clean_num(row[3])
                h = _clean_num(row[4])
                l = _clean_num(row[5])
                c = _clean_num(row[6])
                if not dt or dt in seen or None in (o, h, l, c) or c <= 0:
                    continue
                seen.add(dt)
                bars.append({
                    "date": dt,
                    "open": round(o, 2),
                    "high": round(h, 2),
                    "low": round(l, 2),
                    "close": round(c, 2),
                    "rawClose": round(c, 2),
                    "volume": int((vol_lots or 0) * 1000),
                })
        except Exception:
            continue
        time.sleep(0.2)
    bars.sort(key=lambda x: x["date"])
    if len(bars) < 30:
        raise RuntimeError(f"TPEx fallback returned insufficient bars ({len(bars)}) for {ticker}")
    return bars


def fetch_stock_ohlcv(
    query: str,
    cache_dir: str | None = None,
    force_refresh: bool = False,
    allow_network: bool = True,
) -> dict:
    """Resolve Taiwan stock query and fetch ~2 years of daily OHLCV via 4-layer cloud fallback."""
    stock = resolve_stock(query, cache_dir=cache_dir, allow_network=False)
    ticker = stock["ticker"]
    cdir = cache_dir or DEFAULT_CACHE_DIR
    cache_path = os.path.join(cdir, f"ohlcv_{ticker}.json")

    stale_cached: dict | None = None
    if os.path.isfile(cache_path):
        try:
            with open(cache_path, encoding="utf-8-sig") as fh:
                cached = json.load(fh)
            if isinstance(cached.get("bars"), list) and len(cached["bars"]) >= 30:
                if isinstance(cached.get("stock"), dict) and stock.get("name") and stock["name"] != ticker:
                    cached["stock"]["name"] = stock["name"]
                fetched_ts = float(cached.get("fetchedAtEpoch") or 0)
                if not force_refresh and (time.time() - fetched_ts) < OHLCV_TTL_SECONDS:
                    cached["fromCache"] = True
                    return cached
                stale_cached = cached
        except Exception:
            pass

    if not allow_network:
        if stale_cached is not None:
            stale_cached["fromCache"] = True
            stale_cached["isStaleFallback"] = True
            return stale_cached
        raise RuntimeError(f"離線模式且暫無 {ticker} 快取日K資料")

    errors: list[str] = []
    bars: list[dict] | None = None
    source_label = ""
    price_adjusted = False
    resolved_market = stock["market"]
    resolved_symbol = stock["yahooSymbol"]

    alt_market = "OTC" if resolved_market == "TWSE" else "TWSE"
    alt_symbol = f"{ticker}{'.TWO' if alt_market == 'OTC' else '.TW'}"
    symbol_pairs = ((resolved_symbol, resolved_market), (alt_symbol, alt_market))

    # Layer 1: yfinance (Adjusted OHLCV, cloud-friendly TLS)
    for sym, mkt in symbol_pairs:
        try:
            bars = _fetch_yfinance_ohlcv(sym, period="2y")
            resolved_symbol = sym
            resolved_market = mkt
            source_label = f"Yahoo Finance 公開還原權息日K（{sym}）"
            price_adjusted = True
            break
        except Exception as exc:
            errors.append(f"yfinance({sym}): {exc}")

    # Layer 2: Direct Yahoo Chart API (query1/query2 rotation)
    if bars is None:
        for sym, mkt in symbol_pairs:
            try:
                bars = _fetch_yahoo_chart_ohlcv(sym, range_str="2y")
                resolved_symbol = sym
                resolved_market = mkt
                source_label = f"Yahoo Chart 公開還原權息日K（{sym}）"
                price_adjusted = True
                break
            except Exception as exc:
                errors.append(f"YahooChart({sym}): {exc}")

    # Layer 3: FinMind Free Public REST API (reliable from overseas cloud IPs)
    if bars is None:
        try:
            bars = _fetch_finmind_ohlcv(ticker, days_back=730)
            source_label = f"FinMind 公開日K備援（{ticker}，未還原除權息）"
            price_adjusted = False
        except Exception as exc:
            errors.append(f"FinMind({ticker}): {exc}")

    # Layer 4: Official TWSE / TPEx monthly endpoints
    if bars is None:
        try:
            if resolved_market == "OTC":
                bars = _fetch_tpex_fallback(ticker, months_back=14)
                source_label = f"TPEx 櫃買中心官方日K（{ticker}，未還原除權息）"
            else:
                bars = _fetch_twse_fallback(ticker, months_back=14)
                source_label = f"TWSE 證交所官方日K（{ticker}，未還原除權息）"
            price_adjusted = False
        except Exception as exc:
            errors.append(f"Official({resolved_market}): {exc}")

    # Emergency fallback: return stale ephemeral cache rather than crashing
    if bars is None:
        if stale_cached is not None:
            stale_cached["fromCache"] = True
            stale_cached["isStaleFallback"] = True
            stale_cached["sourceLabel"] = f"{stale_cached.get('sourceLabel', '快取')}（外部資料源暫時忙碌，顯示先前快取）"
            return stale_cached
        raise RuntimeError("目前無法取得外部免費公開日K資料，請稍後再試（詳情：" + " | ".join(errors[:3]) + "）")

    stock_out = {
        "ticker": ticker,
        "name": stock["name"],
        "market": resolved_market,
        "yahooSymbol": resolved_symbol,
    }
    payload = {
        "stock": stock_out,
        "fetchedAt": datetime.datetime.now(TAIPEI_TZ).isoformat(timespec="seconds"),
        "fetchedAtEpoch": time.time(),
        "sourceLabel": source_label,
        "priceAdjusted": price_adjusted,
        "fromCache": False,
        "isStaleFallback": False,
        "barsCount": len(bars),
        "bars": bars,
    }
    try:
        os.makedirs(cdir, exist_ok=True)
        with open(cache_path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False)
    except OSError:
        pass
    return payload
