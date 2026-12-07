#!/usr/bin/env python3
"""Deterministic 6-Dimension Key Price Analysis Engine for Taiwan Stocks.

Zero LLM mental math, 100% deterministic calculation, Impact ≠ Recommendation.

Six deterministic analytical dimensions:
  1. Volume Profile (Daily-bar approximation [ESTIMATE]: VPOC, 70% Value Area, HVN)
  2. Swing Pivot Support / Resistance Clustering (local highs/lows with touch dates)
  3. Statistical & Moving-Average Position (Daily & Weekly Bollinger ±2σ, MA20/60/120/240)
  4. Unfilled Price Gaps (>= 2.0%)
  5. Prior High / Prior Low Breakout & Breakdown Detection (突破前高／跌破前低與角色互換)
  6. MA20 (月線) & MA60 (季線) Breakout / Breakdown Tracking (突破／跌破月線、季線)

All candidate levels are clustered (±2.6%) into high-signal Confluence Key Price Zones
with explicit, verifiable mathematical reasons in Traditional Chinese.
"""
from __future__ import annotations

import datetime
import math
import statistics


WINDOW_BARS = {
    "6m": 125,
    "1y": 250,
}


def _round2(v: float | None) -> float | None:
    if v is None or not math.isfinite(v):
        return None
    return round(float(v), 2)


def _sma_series(closes: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if period <= 0 or len(closes) < period:
        return out
    running = sum(closes[:period])
    out[period - 1] = running / period
    for i in range(period, len(closes)):
        running += closes[i] - closes[i - period]
        out[i] = running / period
    return out


def _bollinger_series(closes: list[float], period: int = 20, num_std: float = 2.0) -> tuple[list[float | None], list[float | None], list[float | None]]:
    mid = _sma_series(closes, period)
    upper: list[float | None] = [None] * len(closes)
    lower: list[float | None] = [None] * len(closes)
    for i in range(period - 1, len(closes)):
        window = closes[i - period + 1 : i + 1]
        mean_v = mid[i]
        assert mean_v is not None
        sd = statistics.pstdev(window)
        upper[i] = mean_v + num_std * sd
        lower[i] = mean_v - num_std * sd
    return upper, mid, lower


def _aggregate_weekly_bars(bars: list[dict]) -> list[dict]:
    """Aggregate daily OHLCV into ISO-week weekly OHLCV bars."""
    buckets: dict[tuple[int, int], dict] = {}
    order: list[tuple[int, int]] = []
    for b in bars:
        dt = datetime.date.fromisoformat(b["date"])
        key = (dt.isocalendar().year, dt.isocalendar().week)
        if key not in buckets:
            order.append(key)
            buckets[key] = {
                "date": b["date"],
                "open": b["open"],
                "high": b["high"],
                "low": b["low"],
                "close": b["close"],
                "volume": b["volume"],
            }
        else:
            cur = buckets[key]
            cur["date"] = b["date"]
            cur["high"] = max(cur["high"], b["high"])
            cur["low"] = min(cur["low"], b["low"])
            cur["close"] = b["close"]
            cur["volume"] += b["volume"]
    return [buckets[k] for k in order]


def _compute_volume_profile(bars: list[dict], num_bins: int = 32) -> dict:
    """Daily-bar Volume-by-Price approximation ([ESTIMATE])."""
    lows = [b["low"] for b in bars if b["low"] > 0]
    highs = [b["high"] for b in bars if b["high"] > 0]
    p_min = min(lows)
    p_max = max(highs)
    if p_max <= p_min:
        p_max = p_min * 1.01

    step = (p_max - p_min) / num_bins
    bins = [
        {
            "index": i,
            "low": round(p_min + i * step, 2),
            "high": round(p_min + (i + 1) * step, 2),
            "center": round(p_min + (i + 0.5) * step, 2),
            "volume": 0.0,
        }
        for i in range(num_bins)
    ]

    total_vol = 0.0
    for b in bars:
        vol = float(b.get("volume") or 0)
        if vol <= 0:
            continue
        total_vol += vol
        b_lo = b["low"]
        b_hi = b["high"]
        lo_idx = max(0, min(num_bins - 1, int((b_lo - p_min) / step)))
        hi_idx = max(0, min(num_bins - 1, int((b_hi - p_min) / step)))
        span = hi_idx - lo_idx + 1
        per_bin = vol / span
        for idx in range(lo_idx, hi_idx + 1):
            bins[idx]["volume"] += per_bin

    if total_vol <= 0:
        return {"bins": bins, "vpoc": None, "val": None, "vah": None, "hvnNodes": []}

    for bn in bins:
        bn["sharePct"] = round((bn["volume"] / total_vol) * 100.0, 2)
        bn["volume"] = round(bn["volume"], 0)

    vpoc_idx = max(range(num_bins), key=lambda i: bins[i]["volume"])
    vpoc = dict(bins[vpoc_idx])

    # 70% Value Area expanding outward from VPOC
    target_vol = total_vol * 0.70
    acc_vol = bins[vpoc_idx]["volume"]
    left = vpoc_idx
    right = vpoc_idx
    while acc_vol < target_vol and (left > 0 or right < num_bins - 1):
        left_vol = bins[left - 1]["volume"] if left > 0 else -1.0
        right_vol = bins[right + 1]["volume"] if right < num_bins - 1 else -1.0
        if right_vol >= left_vol and right < num_bins - 1:
            right += 1
            acc_vol += bins[right]["volume"]
        elif left > 0:
            left -= 1
            acc_vol += bins[left]["volume"]
        else:
            break

    # Local peak High-Volume Nodes (separated by at least 3 bins)
    avg_bin_vol = total_vol / num_bins
    peaks = []
    for i in range(num_bins):
        v = bins[i]["volume"]
        left_ok = (i == 0) or (v >= bins[i - 1]["volume"])
        right_ok = (i == num_bins - 1) or (v >= bins[i + 1]["volume"])
        if left_ok and right_ok and v >= avg_bin_vol * 1.25:
            peaks.append(bins[i])
    peaks.sort(key=lambda x: x["volume"], reverse=True)
    hvn_nodes = []
    for pk in peaks:
        if all(abs(pk["index"] - chosen["index"]) >= 3 for chosen in hvn_nodes):
            hvn_nodes.append(pk)
        if len(hvn_nodes) >= 3:
            break

    return {
        "bins": bins,
        "vpoc": vpoc,
        "val": bins[left]["low"],
        "vah": bins[right]["high"],
        "hvnNodes": hvn_nodes,
    }


def _detect_swing_pivots(bars: list[dict], radius: int = 8) -> tuple[list[dict], list[dict]]:
    highs: list[dict] = []
    lows: list[dict] = []
    n = len(bars)
    if n < radius * 2 + 1:
        return highs, lows
    for i in range(radius, n - radius):
        cur_h = bars[i]["high"]
        cur_l = bars[i]["low"]
        if all(cur_h >= bars[j]["high"] for j in range(i - radius, i + radius + 1) if j != i) and any(
            cur_h > bars[j]["high"] for j in range(i - radius, i + radius + 1) if j != i
        ):
            highs.append({"index": i, "date": bars[i]["date"], "price": cur_h})
        if all(cur_l <= bars[j]["low"] for j in range(i - radius, i + radius + 1) if j != i) and any(
            cur_l < bars[j]["low"] for j in range(i - radius, i + radius + 1) if j != i
        ):
            lows.append({"index": i, "date": bars[i]["date"], "price": cur_l})
    return highs, lows


def _cluster_pivots(pivots: list[dict], tol_pct: float = 0.03) -> list[dict]:
    if not pivots:
        return []
    ordered = sorted(pivots, key=lambda x: x["price"])
    clusters: list[list[dict]] = []
    for pv in ordered:
        if not clusters:
            clusters.append([pv])
            continue
        cur = clusters[-1]
        ref = statistics.mean(x["price"] for x in cur)
        if abs(pv["price"] - ref) / ref <= tol_pct:
            cur.append(pv)
        else:
            clusters.append([pv])

    out = []
    for cl in clusters:
        prices = [x["price"] for x in cl]
        dates = sorted({x["date"] for x in cl})
        out.append({
            "low": round(min(prices), 2),
            "high": round(max(prices), 2),
            "center": round(statistics.mean(prices), 2),
            "touches": len(cl),
            "dates": dates,
            "latestIndex": max(x["index"] for x in cl),
        })
    return out


def _detect_unfilled_gaps(bars: list[dict], min_gap_pct: float = 0.02) -> list[dict]:
    gaps: list[dict] = []
    n = len(bars)
    for i in range(1, n):
        prev_b = bars[i - 1]
        cur_b = bars[i]
        base_c = prev_b["close"]
        if base_c <= 0:
            continue
        # Upward gap
        if cur_b["low"] > prev_b["high"]:
            gap_pct = (cur_b["low"] - prev_b["high"]) / base_c
            if gap_pct >= min_gap_pct:
                subsequent_min = min((bars[j]["low"] for j in range(i + 1, n)), default=cur_b["low"])
                if subsequent_min > prev_b["high"]:
                    gaps.append({
                        "direction": "UP",
                        "date": cur_b["date"],
                        "low": round(prev_b["high"], 2),
                        "high": round(cur_b["low"], 2),
                        "center": round((prev_b["high"] + cur_b["low"]) / 2.0, 2),
                        "gapPct": round(gap_pct * 100.0, 2),
                    })
        # Downward gap
        elif cur_b["high"] < prev_b["low"]:
            gap_pct = (prev_b["low"] - cur_b["high"]) / base_c
            if gap_pct >= min_gap_pct:
                subsequent_max = max((bars[j]["high"] for j in range(i + 1, n)), default=cur_b["high"])
                if subsequent_max < prev_b["low"]:
                    gaps.append({
                        "direction": "DOWN",
                        "date": cur_b["date"],
                        "low": round(cur_b["high"], 2),
                        "high": round(prev_b["low"], 2),
                        "center": round((cur_b["high"] + prev_b["low"]) / 2.0, 2),
                        "gapPct": round(gap_pct * 100.0, 2),
                    })
    return gaps[-4:]


def _analyze_ma_cross(
    bars_full: list[dict],
    ma_series: list[float | None],
    label: str,
    period: int,
    recent_window: int = 10,
) -> dict:
    """Analyze exact current position & most recent breakout/breakdown across MA20 (月線) or MA60 (季線)."""
    n = len(bars_full)
    latest_close = bars_full[-1]["close"]
    latest_ma = ma_series[-1]
    if latest_ma is None or latest_ma <= 0:
        return {
            "label": label,
            "period": period,
            "value": None,
            "position": "UNKNOWN",
            "biasPct": None,
            "slope": "UNKNOWN",
            "lastCrossType": None,
            "lastCrossDate": None,
            "barsSinceCross": None,
            "isRecentCross": False,
            "summary": f"{label}（MA{period}）歷史樣本不足，暫無法計算。",
        }

    position = "ABOVE" if latest_close >= latest_ma else "BELOW"
    bias_pct = round(((latest_close - latest_ma) / latest_ma) * 100.0, 2)

    prev5_ma = ma_series[max(0, n - 6)]
    if prev5_ma is not None and prev5_ma > 0:
        slope_pct = (latest_ma - prev5_ma) / prev5_ma
        slope = "UP" if slope_pct > 0.002 else ("DOWN" if slope_pct < -0.002 else "FLAT")
    else:
        slope = "FLAT"

    last_cross_type = None
    last_cross_date = None
    bars_since = None
    for i in range(n - 1, 0, -1):
        ma_cur = ma_series[i]
        ma_prev = ma_series[i - 1]
        if ma_cur is None or ma_prev is None:
            break
        c_cur = bars_full[i]["close"]
        c_prev = bars_full[i - 1]["close"]
        if c_prev < ma_prev and c_cur >= ma_cur:
            last_cross_type = "BREAKOUT"
            last_cross_date = bars_full[i]["date"]
            bars_since = (n - 1) - i
            break
        if c_prev >= ma_prev and c_cur < ma_cur:
            last_cross_type = "BREAKDOWN"
            last_cross_date = bars_full[i]["date"]
            bars_since = (n - 1) - i
            break

    is_recent = bool(bars_since is not None and bars_since <= recent_window)
    slope_zh = {"UP": "上揚", "DOWN": "下彎", "FLAT": "走平"}.get(slope, "走平")
    if last_cross_type == "BREAKOUT" and position == "ABOVE":
        cross_desc = (
            f"近 {bars_since + 1} 日剛向上突破{label}（{last_cross_date}）"
            if is_recent
            else f"自 {last_cross_date} 突破並站穩{label}上方（已 {bars_since + 1} 日）"
        )
        role_desc = f"{label}目前轉為下方支撐參考"
    elif last_cross_type == "BREAKDOWN" and position == "BELOW":
        cross_desc = (
            f"近 {bars_since + 1} 日剛向下跌破{label}（{last_cross_date}）"
            if is_recent
            else f"自 {last_cross_date} 跌破並位於{label}下方（已 {bars_since + 1} 日）"
        )
        role_desc = f"{label}目前轉為上方壓力參考"
    else:
        cross_desc = f"現價位於{label}{'上方' if position == 'ABOVE' else '下方'}"
        role_desc = f"{label}目前為{'支撐' if position == 'ABOVE' else '壓力'}參考"

    summary = f"{label}（MA{period} = {latest_ma:.2f}，趨勢{slope_zh}，乖離 {bias_pct:+.2f}%）：{cross_desc}，{role_desc}。"

    return {
        "label": label,
        "period": period,
        "value": round(latest_ma, 2),
        "position": position,
        "biasPct": bias_pct,
        "slope": slope,
        "lastCrossType": last_cross_type,
        "lastCrossDate": last_cross_date,
        "barsSinceCross": bars_since,
        "isRecentCross": is_recent,
        "summary": summary,
    }


def _analyze_prior_high_low(bars: list[dict], swing_highs: list[dict], swing_lows: list[dict], recent_bars: int = 10) -> dict:
    """Detect breakouts above prior highs & breakdowns below prior lows (突破前高／跌破前低)."""
    n = len(bars)
    latest_bar = bars[-1]
    latest_close = latest_bar["close"]
    cutoff_idx = max(0, n - recent_bars - 1)

    prior_highs = [p for p in swing_highs if p["index"] <= cutoff_idx]
    prior_lows = [p for p in swing_lows if p["index"] <= cutoff_idx]

    if cutoff_idx >= 10:
        pre_slice = bars[: cutoff_idx + 1]
        max_b = max(pre_slice, key=lambda b: b["high"])
        min_b = min(pre_slice, key=lambda b: b["low"])
        if not any(abs(p["price"] - max_b["high"]) / max_b["high"] < 0.005 for p in prior_highs):
            prior_highs.append({"index": pre_slice.index(max_b), "date": max_b["date"], "price": max_b["high"], "isRangeExtreme": True})
        if not any(abs(p["price"] - min_b["low"]) / min_b["low"] < 0.005 for p in prior_lows):
            prior_lows.append({"index": pre_slice.index(min_b), "date": min_b["date"], "price": min_b["low"], "isRangeExtreme": True})

    # 1. Check Breakout above ACTIVE Prior High
    broken_high = None
    active_prior_highs = []
    for p in prior_highs:
        mid_closes = [bars[j]["close"] for j in range(p["index"] + 1, cutoff_idx + 1)]
        if not mid_closes or max(mid_closes) <= p["price"] * 1.01:
            active_prior_highs.append(p)
    broken_high_candidates = [p for p in active_prior_highs if latest_close > p["price"]]
    if broken_high_candidates:
        target = max(broken_high_candidates, key=lambda p: p["price"])
        breakout_date = None
        bars_since = None
        for i in range(n - 1, max(target["index"], 0), -1):
            if bars[i]["close"] > target["price"] and bars[i - 1]["close"] <= target["price"]:
                breakout_date = bars[i]["date"]
                bars_since = (n - 1) - i
                break
        if breakout_date is not None and bars_since is not None and bars_since <= 15:
            pct_above = round(((latest_close - target["price"]) / target["price"]) * 100.0, 2)
            broken_high = {
                "type": "BREAKOUT_PRIOR_HIGH",
                "priorPrice": round(target["price"], 2),
                "formedDate": target["date"],
                "eventDate": breakout_date,
                "barsSince": bars_since,
                "pctFromLevel": pct_above,
                "summary": (
                    f"突破前高：{breakout_date} 收盤站上 {target['date']} 前高 {target['price']:.2f} "
                    f"（目前高於前高 {pct_above:+.2f}%），原前高壓力帶轉為回測支撐參考。"
                ),
            }

    # 2. Check Breakdown below ACTIVE Prior Low
    broken_low = None
    active_prior_lows = []
    for p in prior_lows:
        mid_closes = [bars[j]["close"] for j in range(p["index"] + 1, cutoff_idx + 1)]
        if not mid_closes or min(mid_closes) >= p["price"] * 0.99:
            active_prior_lows.append(p)
    broken_low_candidates = [p for p in active_prior_lows if latest_close < p["price"]]
    if broken_low_candidates:
        target = min(broken_low_candidates, key=lambda p: p["price"])
        breakdown_date = None
        bars_since = None
        for i in range(n - 1, max(target["index"], 0), -1):
            if bars[i]["close"] < target["price"] and bars[i - 1]["close"] >= target["price"]:
                breakdown_date = bars[i]["date"]
                bars_since = (n - 1) - i
                break
        if breakdown_date is not None and bars_since is not None and bars_since <= 15:
            pct_below = round(((latest_close - target["price"]) / target["price"]) * 100.0, 2)
            broken_low = {
                "type": "BREAKDOWN_PRIOR_LOW",
                "priorPrice": round(target["price"], 2),
                "formedDate": target["date"],
                "eventDate": breakdown_date,
                "barsSince": bars_since,
                "pctFromLevel": pct_below,
                "summary": (
                    f"跌破前低：{breakdown_date} 收盤失守 {target['date']} 前低 {target['price']:.2f} "
                    f"（目前低於前低 {pct_below:+.2f}%），原前低支撐帶轉為反彈壓力參考。"
                ),
            }

    # 3. Nearest overhead prior high & nearest underlying prior low
    overhead = [p for p in prior_highs if p["price"] >= latest_close * 1.005]
    if not overhead:
        max_all = max(bars, key=lambda b: b["high"])
        if max_all["high"] > latest_close * 1.005:
            overhead = [{"date": max_all["date"], "price": max_all["high"]}]
    nearest_overhead_high = min(overhead, key=lambda p: p["price"]) if overhead else None

    underlying = [p for p in prior_lows if p["price"] <= latest_close * 0.995]
    if not underlying:
        min_all = min(bars, key=lambda b: b["low"])
        if min_all["low"] < latest_close * 0.995:
            underlying = [{"date": min_all["date"], "price": min_all["low"]}]
    nearest_underlying_low = max(underlying, key=lambda p: p["price"]) if underlying else None

    return {
        "breakoutPriorHigh": broken_high,
        "breakdownPriorLow": broken_low,
        "nearestOverheadHigh": (
            {"price": round(nearest_overhead_high["price"], 2), "date": nearest_overhead_high["date"]}
            if nearest_overhead_high
            else None
        ),
        "nearestUnderlyingLow": (
            {"price": round(nearest_underlying_low["price"], 2), "date": nearest_underlying_low["date"]}
            if nearest_underlying_low
            else None
        ),
    }


def _cluster_confluence_zones(candidates: list[dict], current_price: float, tol_pct: float = 0.026) -> list[dict]:
    """Merge nearby candidate anchors (±2.6%) into clean Confluence Key Price Zones."""
    valid = [c for c in candidates if c.get("price") is not None and c["price"] > 0]
    if not valid:
        return []
    valid.sort(key=lambda x: x["price"])

    groups: list[list[dict]] = []
    for cand in valid:
        if not groups:
            groups.append([cand])
            continue
        cur = groups[-1]
        ref = sum(x["price"] * x["weight"] for x in cur) / sum(x["weight"] for x in cur)
        if abs(cand["price"] - ref) / ref <= tol_pct:
            cur.append(cand)
        else:
            groups.append([cand])

    zones: list[dict] = []
    for grp in groups:
        lows = [x.get("low", x["price"]) for x in grp]
        highs = [x.get("high", x["price"]) for x in grp]
        w_sum = sum(x["weight"] for x in grp)
        center = sum(x["price"] * x["weight"] for x in grp) / w_sum
        z_low = min(min(lows), center * 0.992)
        z_high = max(max(highs), center * 1.008)
        z_low = max(z_low, center * 0.965)
        z_high = min(z_high, center * 1.035)

        distinct_cats = sorted({x["category"] for x in grp})
        total_score = round(sum(x["weight"] for x in grp) + (len(distinct_cats) - 1) * 0.85, 2)

        if len(distinct_cats) >= 3 or total_score >= 4.2:
            strength = "STRONG"
            strength_zh = "強"
        elif len(distinct_cats) >= 2 or total_score >= 2.2:
            strength = "MEDIUM"
            strength_zh = "中"
        else:
            strength = "WATCH"
            strength_zh = "觀察"

        dist_pct = round(((center - current_price) / current_price) * 100.0, 2)
        if abs(dist_pct) <= 1.5:
            role = "CURRENT_ZONE"
            role_zh = "現價匯聚帶"
        elif dist_pct > 0:
            role = "RESISTANCE"
            role_zh = "上方壓力帶"
        else:
            role = "SUPPORT"
            role_zh = "下方支撐帶"

        grp_sorted = sorted(grp, key=lambda x: x["weight"], reverse=True)
        reasons = []
        tags = []
        seen_r: set[str] = set()
        for item in grp_sorted:
            if item["tag"] not in tags:
                tags.append(item["tag"])
            if item["reason"] not in seen_r:
                seen_r.add(item["reason"])
                reasons.append(item["reason"])

        zones.append({
            "role": role,
            "roleZh": role_zh,
            "low": round(z_low, 2),
            "high": round(z_high, 2),
            "center": round(center, 2),
            "distancePct": dist_pct,
            "strength": strength,
            "strengthZh": strength_zh,
            "score": total_score,
            "factorCount": len(distinct_cats),
            "tags": tags,
            "reasons": reasons,
        })

    res_zones = sorted([z for z in zones if z["role"] == "RESISTANCE"], key=lambda z: (-z["score"], abs(z["distancePct"])))[:4]
    res_zones.sort(key=lambda z: z["center"], reverse=True)

    cur_zones = sorted([z for z in zones if z["role"] == "CURRENT_ZONE"], key=lambda z: -z["score"])[:2]

    sup_zones = sorted([z for z in zones if z["role"] == "SUPPORT"], key=lambda z: (-z["score"], abs(z["distancePct"])))[:4]
    sup_zones.sort(key=lambda z: z["center"], reverse=True)

    return res_zones + cur_zones + sup_zones


def analyze_key_prices(bars_full: list[dict], stock_info: dict, window: str = "1y", source_meta: dict | None = None) -> dict:
    """Run full 6-dimension deterministic Key Price Analysis on daily OHLCV bars."""
    if not bars_full or len(bars_full) < 25:
        raise ValueError(f"有效日K筆數不足（{len(bars_full) if bars_full else 0} 筆），至少需要 25 個交易日。")

    win_key = "6m" if str(window).lower() in ("6m", "half", "125") else "1y"
    win_size = WINDOW_BARS[win_key]
    bars_full = sorted(bars_full, key=lambda x: x["date"])

    closes_full = [float(b["close"]) for b in bars_full]
    ma20_full = _sma_series(closes_full, 20)
    ma60_full = _sma_series(closes_full, 60)
    ma120_full = _sma_series(closes_full, 120)
    ma240_full = _sma_series(closes_full, 240)
    bb_up_full, bb_mid_full, bb_lo_full = _bollinger_series(closes_full, 20, 2.0)

    # Weekly Bollinger Bands (20W, ±2σ)
    weekly_bars = _aggregate_weekly_bars(bars_full)
    w_closes = [float(b["close"]) for b in weekly_bars]
    w_up, w_mid, w_lo = _bollinger_series(w_closes, 20, 2.0)

    start_idx = max(0, len(bars_full) - win_size)
    win_bars = bars_full[start_idx:]
    latest = bars_full[-1]
    prev_bar = bars_full[-2]
    current_price = float(latest["close"])
    day_change = round(current_price - float(prev_bar["close"]), 2)
    day_change_pct = round((day_change / float(prev_bar["close"])) * 100.0, 2) if prev_bar["close"] > 0 else 0.0

    # Daily & Weekly Bollinger snapshot
    d_up, d_mid, d_lo = bb_up_full[-1], bb_mid_full[-1], bb_lo_full[-1]
    d_sd = ((d_up - d_mid) / 2.0) if (d_up is not None and d_mid is not None and d_up > d_mid) else None
    d_z = round((current_price - d_mid) / d_sd, 2) if (d_sd and d_sd > 0 and d_mid is not None) else None
    d_pctb = round((current_price - d_lo) / (d_up - d_lo), 3) if (d_up is not None and d_lo is not None and d_up > d_lo) else None

    wk_up, wk_mid, wk_lo = (w_up[-1], w_mid[-1], w_lo[-1]) if weekly_bars else (None, None, None)
    wk_sd = ((wk_up - wk_mid) / 2.0) if (wk_up is not None and wk_mid is not None and wk_up > wk_mid) else None
    wk_z = round((current_price - wk_mid) / wk_sd, 2) if (wk_sd and wk_sd > 0 and wk_mid is not None) else None
    wk_pctb = round((current_price - wk_lo) / (wk_up - wk_lo), 3) if (wk_up is not None and wk_lo is not None and wk_up > wk_lo) else None

    # Dimension 1: Volume Profile
    vp = _compute_volume_profile(win_bars, num_bins=32)

    # Dimension 2: Swing Pivots
    pivot_radius = 6 if win_key == "6m" else 9
    sw_highs, sw_lows = _detect_swing_pivots(win_bars, radius=pivot_radius)
    high_clusters = _cluster_pivots(sw_highs, tol_pct=0.03)
    low_clusters = _cluster_pivots(sw_lows, tol_pct=0.03)

    # Dimension 4: Unfilled Gaps
    unfilled_gaps = _detect_unfilled_gaps(win_bars, min_gap_pct=0.02)

    # Dimension 5: Prior High / Prior Low Breakout & Breakdown
    prior_hl = _analyze_prior_high_low(win_bars, sw_highs, sw_lows, recent_bars=10)

    # Dimension 6: MA20 (月線) & MA60 (季線) Breakout / Breakdown
    ma20_status = _analyze_ma_cross(bars_full, ma20_full, label="月線", period=20, recent_window=10)
    ma60_status = _analyze_ma_cross(bars_full, ma60_full, label="季線", period=60, recent_window=10)

    ma120_val = _round2(ma120_full[-1])
    ma240_val = _round2(ma240_full[-1])
    win_high_bar = max(win_bars, key=lambda b: b["high"])
    win_low_bar = min(win_bars, key=lambda b: b["low"])

    # Active structural signals summary (top strip badges)
    active_signals: list[dict] = []
    for ma_st in (ma20_status, ma60_status):
        if ma_st["value"] is None:
            continue
        if ma_st["isRecentCross"] and ma_st["lastCrossType"] == "BREAKOUT":
            active_signals.append({
                "kind": "BULL_STRUCTURE",
                "code": f"BREAKOUT_MA{ma_st['period']}",
                "badge": f"突破{ma_st['label']} (MA{ma_st['period']})",
                "detail": ma_st["summary"],
            })
        elif ma_st["isRecentCross"] and ma_st["lastCrossType"] == "BREAKDOWN":
            active_signals.append({
                "kind": "BEAR_STRUCTURE",
                "code": f"BREAKDOWN_MA{ma_st['period']}",
                "badge": f"跌破{ma_st['label']} (MA{ma_st['period']})",
                "detail": ma_st["summary"],
            })
        else:
            active_signals.append({
                "kind": "NEUTRAL_STRUCTURE",
                "code": f"{ma_st['position']}_MA{ma_st['period']}",
                "badge": f"{'站上' if ma_st['position'] == 'ABOVE' else '位於'}{ma_st['label']}{'之上' if ma_st['position'] == 'ABOVE' else '之下'} ({ma_st['biasPct']:+.1f}%)",
                "detail": ma_st["summary"],
            })

    if prior_hl["breakoutPriorHigh"]:
        bh = prior_hl["breakoutPriorHigh"]
        active_signals.append({
            "kind": "BULL_STRUCTURE",
            "code": "BREAKOUT_PRIOR_HIGH",
            "badge": f"突破前高 {bh['priorPrice']:.2f}",
            "detail": bh["summary"],
        })
    if prior_hl["breakdownPriorLow"]:
        bl = prior_hl["breakdownPriorLow"]
        active_signals.append({
            "kind": "BEAR_STRUCTURE",
            "code": "BREAKDOWN_PRIOR_LOW",
            "badge": f"跌破前低 {bl['priorPrice']:.2f}",
            "detail": bl["summary"],
        })

    if wk_z is not None and wk_z <= -1.6:
        active_signals.append({
            "kind": "LEFT_SIDE_EXTREME",
            "code": "WEEKLY_BB_LOWER_NEAR",
            "badge": f"逼近週線布林 -2σ (Z={wk_z:+.2f})",
            "detail": f"現價位於週線 20W 布林下軌（{wk_lo:.2f}）附近，統計位置偏向超跌區間（非買賣指令）。",
        })
    elif wk_z is not None and wk_z >= 1.6:
        active_signals.append({
            "kind": "OVEREXTENDED_EXTREME",
            "code": "WEEKLY_BB_UPPER_NEAR",
            "badge": f"逼近週線布林 +2σ (Z={wk_z:+.2f})",
            "detail": f"現價位於週線 20W 布林上軌（{wk_up:.2f}）附近，統計乖離偏高（非買賣指令）。",
        })

    # Build candidate pool from all 6 dimensions
    candidates: list[dict] = []
    win_zh = "近半年" if win_key == "6m" else "近一年"

    # 1. Volume Profile candidates
    if vp["vpoc"]:
        v0 = vp["vpoc"]
        candidates.append({
            "price": v0["center"],
            "low": v0["low"],
            "high": v0["high"],
            "weight": 2.4,
            "category": "VOLUME_PROFILE",
            "tag": "最大成交密集區 (VPOC)",
            "reason": f"[ESTIMATE] {win_zh}最大成交密集帶（{v0['low']:.2f}–{v0['high']:.2f}，占總成交量 {v0['sharePct']:.1f}%），屬中期核心換手成本區。",
        })
    for hvn in vp["hvnNodes"]:
        if vp["vpoc"] and hvn["index"] == vp["vpoc"]["index"]:
            continue
        candidates.append({
            "price": hvn["center"],
            "low": hvn["low"],
            "high": hvn["high"],
            "weight": 1.6,
            "category": "VOLUME_PROFILE",
            "tag": "高量換手帶 (HVN)",
            "reason": f"[ESTIMATE] {win_zh}次要高成交量節點（{hvn['low']:.2f}–{hvn['high']:.2f}，占總量 {hvn['sharePct']:.1f}%）。",
        })
    if vp["val"] is not None:
        candidates.append({
            "price": vp["val"],
            "weight": 1.1,
            "category": "VOLUME_PROFILE",
            "tag": "70% 成交區下緣 (VAL)",
            "reason": f"[ESTIMATE] {win_zh} 70% 核心成交量分布下緣（VAL = {vp['val']:.2f}）。",
        })
    if vp["vah"] is not None:
        candidates.append({
            "price": vp["vah"],
            "weight": 1.1,
            "category": "VOLUME_PROFILE",
            "tag": "70% 成交區上緣 (VAH)",
            "reason": f"[ESTIMATE] {win_zh} 70% 核心成交量分布上緣（VAH = {vp['vah']:.2f}）。",
        })

    # 2. Swing Pivot clusters
    for cl in low_clusters:
        w = 1.6 + min(1.2, (cl["touches"] - 1) * 0.6)
        dates_str = "、".join(cl["dates"][-3:])
        candidates.append({
            "price": cl["center"],
            "low": cl["low"],
            "high": cl["high"],
            "weight": w,
            "category": "SWING_PIVOT",
            "tag": f"波段低點 ({cl['touches']}次)",
            "reason": f"[FACT] {win_zh}在 {cl['low']:.2f}–{cl['high']:.2f} 共出現 {cl['touches']} 次波段低點回測（日期：{dates_str}）。",
        })
    for cl in high_clusters:
        w = 1.6 + min(1.2, (cl["touches"] - 1) * 0.6)
        dates_str = "、".join(cl["dates"][-3:])
        candidates.append({
            "price": cl["center"],
            "low": cl["low"],
            "high": cl["high"],
            "weight": w,
            "category": "SWING_PIVOT",
            "tag": f"波段高點 ({cl['touches']}次)",
            "reason": f"[FACT] {win_zh}在 {cl['low']:.2f}–{cl['high']:.2f} 共出現 {cl['touches']} 次波段高點遇壓（日期：{dates_str}）。",
        })

    # 3. MA20, MA60, MA120, MA240 & Weekly Bollinger ±2σ
    if ma20_status["value"] is not None:
        candidates.append({
            "price": ma20_status["value"],
            "weight": 1.8 if ma20_status["isRecentCross"] else 1.3,
            "category": "MA_CROSS",
            "tag": "月線 (MA20)",
            "reason": f"[FACT] {ma20_status['summary']}",
        })
    if ma60_status["value"] is not None:
        candidates.append({
            "price": ma60_status["value"],
            "weight": 2.1 if ma60_status["isRecentCross"] else 1.6,
            "category": "MA_CROSS",
            "tag": "季線 (MA60)",
            "reason": f"[FACT] {ma60_status['summary']}",
        })
    if ma120_val is not None:
        b120 = round(((current_price - ma120_val) / ma120_val) * 100.0, 2)
        candidates.append({
            "price": ma120_val,
            "weight": 1.3,
            "category": "LONG_MA",
            "tag": "半年線 (MA120)",
            "reason": f"[FACT] 半年線（MA120 = {ma120_val:.2f}，現價乖離 {b120:+.2f}%），中期趨勢多空分界參考。",
        })
    if ma240_val is not None:
        b240 = round(((current_price - ma240_val) / ma240_val) * 100.0, 2)
        candidates.append({
            "price": ma240_val,
            "weight": 1.8,
            "category": "LONG_MA",
            "tag": "年線 (MA240)",
            "reason": f"[FACT] 年線（MA240 = {ma240_val:.2f}，現價乖離 {b240:+.2f}%），長期多空結構生命線。",
        })
    if wk_lo is not None:
        candidates.append({
            "price": round(wk_lo, 2),
            "weight": 1.7,
            "category": "BOLLINGER",
            "tag": "週線布林 -2σ",
            "reason": f"[FACT] 週線 Bollinger 下軌 -2σ（{wk_lo:.2f}），長期統計極端下緣參考。",
        })
    if wk_up is not None:
        candidates.append({
            "price": round(wk_up, 2),
            "weight": 1.5,
            "category": "BOLLINGER",
            "tag": "週線布林 +2σ",
            "reason": f"[FACT] 週線 Bollinger 上軌 +2σ（{wk_up:.2f}），長期統計極端上緣參考。",
        })

    # 4. Unfilled Gaps
    for g in unfilled_gaps:
        dir_zh = "向上跳空缺口（支撐參考）" if g["direction"] == "UP" else "向下跳空缺口（壓力參考）"
        candidates.append({
            "price": g["center"],
            "low": g["low"],
            "high": g["high"],
            "weight": 1.6,
            "category": "UNFILLED_GAP",
            "tag": "未回補跳空缺口",
            "reason": f"[FACT] {g['date']} 出現 {g['gapPct']:.1f}% {dir_zh}（{g['low']:.2f}–{g['high']:.2f}），至今尚未回補。",
        })

    # 5. Prior High / Prior Low Breakout & Breakdown anchors
    if prior_hl["breakoutPriorHigh"]:
        bh = prior_hl["breakoutPriorHigh"]
        candidates.append({
            "price": bh["priorPrice"],
            "weight": 2.2,
            "category": "PRIOR_HL_BREAK",
            "tag": "突破前高（轉支撐）",
            "reason": f"[FACT] {bh['summary']}",
        })
    if prior_hl["breakdownPriorLow"]:
        bl = prior_hl["breakdownPriorLow"]
        candidates.append({
            "price": bl["priorPrice"],
            "weight": 2.2,
            "category": "PRIOR_HL_BREAK",
            "tag": "跌破前低（轉壓力）",
            "reason": f"[FACT] {bl['summary']}",
        })
    if prior_hl["nearestOverheadHigh"]:
        oh = prior_hl["nearestOverheadHigh"]
        candidates.append({
            "price": oh["price"],
            "weight": 1.8,
            "category": "PRIOR_HL_BREAK",
            "tag": "前高壓力",
            "reason": f"[FACT] 最近待突破前高為 {oh['price']:.2f}（形成於 {oh['date']}），突破前視為上方關鍵壓力。",
        })
    if prior_hl["nearestUnderlyingLow"]:
        ul = prior_hl["nearestUnderlyingLow"]
        candidates.append({
            "price": ul["price"],
            "weight": 1.8,
            "category": "PRIOR_HL_BREAK",
            "tag": "前低支撐",
            "reason": f"[FACT] 最近防守前低為 {ul['price']:.2f}（形成於 {ul['date']}），跌破前視為下方結構支撐。",
        })

    zones = _cluster_confluence_zones(candidates, current_price=current_price, tol_pct=0.026)

    chart_bars = []
    for offset, b in enumerate(win_bars):
        gi = start_idx + offset
        chart_bars.append({
            "date": b["date"],
            "open": b["open"],
            "high": b["high"],
            "low": b["low"],
            "close": b["close"],
            "volume": b["volume"],
            "ma20": _round2(ma20_full[gi]),
            "ma60": _round2(ma60_full[gi]),
            "ma240": _round2(ma240_full[gi]),
            "bbUpper": _round2(bb_up_full[gi]),
            "bbLower": _round2(bb_lo_full[gi]),
        })

    return {
        "stock": stock_info,
        "window": win_key,
        "windowLabel": "近半年（6M）" if win_key == "6m" else "近一年（1Y）",
        "asOf": latest["date"],
        "barsCount": len(win_bars),
        "source": source_meta or {},
        "quote": {
            "close": round(current_price, 2),
            "open": round(float(latest["open"]), 2),
            "high": round(float(latest["high"]), 2),
            "low": round(float(latest["low"]), 2),
            "volume": int(latest["volume"]),
            "dayChange": day_change,
            "dayChangePct": day_change_pct,
            "windowHigh": round(float(win_high_bar["high"]), 2),
            "windowHighDate": win_high_bar["date"],
            "windowLow": round(float(win_low_bar["low"]), 2),
            "windowLowDate": win_low_bar["date"],
        },
        "indicators": {
            "ma20": ma20_status,
            "ma60": ma60_status,
            "ma120": ma120_val,
            "ma240": ma240_val,
            "dailyBB": {
                "upper": _round2(d_up),
                "mid": _round2(d_mid),
                "lower": _round2(d_lo),
                "zScore": d_z,
                "pctB": d_pctb,
            },
            "weeklyBB": {
                "upper": _round2(wk_up),
                "mid": _round2(wk_mid),
                "lower": _round2(wk_lo),
                "zScore": wk_z,
                "pctB": wk_pctb,
            },
            "priorHighLow": prior_hl,
            "unfilledGaps": unfilled_gaps,
        },
        "activeSignals": active_signals,
        "volumeProfile": vp,
        "keyPriceZones": zones,
        "chartBars": chart_bars,
        "governanceNote": "本工具為 100% 確定性數學觀察工具，僅提供歷史量能、技術統計與結構價位參考，不構成任何投資或買賣建議（Impact ≠ Recommendation）。",
    }
