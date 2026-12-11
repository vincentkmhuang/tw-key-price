#!/usr/bin/env python3
"""Taiwan Key Price Analysis — Standalone Cloud Web App (Streamlit + Hugging Face Spaces).

100% deterministic 6-dimension key price analysis for Taiwan stocks (TWSE + TPEx OTC).
- Zero personal data, zero server-side notes, stateless per visitor
- 4-layer free public data pipeline with in-memory & /tmp caching
- Optional friend passcode protection via APP_ACCESS_CODE environment secret
- Impact != Recommendation (strictly observational, never buy/sell advice)
"""
from __future__ import annotations

import hmac
import html
import os
import textwrap
import time
from typing import Any

import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from engine.data_fetcher import fetch_stock_ohlcv
from engine.key_price_engine import analyze_key_prices
from engine.tw_stock_catalog import FEATURED_BENCHMARKS, load_catalog

# ---------------------------------------------------------------------------
# Page Configuration & Styling (Taiwan convention: Red Up / Green Down)
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="台股關鍵價位觀察工具",
    page_icon="📐",
    layout="wide",
    initial_sidebar_state="collapsed",
)

CUSTOM_CSS = """
<style>
  :root {
    --kp-bg-canvas: #F8FAFC;
    --kp-bg-surface: #FFFFFF;
    --kp-bg-header: #0F172A;
    --kp-bg-subtle: #F1F5F9;
    --kp-border: #E2E8F0;
    --kp-border-strong: #CBD5E1;
    --kp-text-primary: #0F172A;
    --kp-text-secondary: #334155;
    --kp-text-muted: #64748B;
    --kp-accent: #2563EB;
    --kp-accent-soft: #EFF6FF;
    --kp-accent-border: #BFDBFE;
    --kp-tw-up: #DC2626;
    --kp-tw-up-soft: #FEF2F2;
    --kp-tw-up-border: #FECACA;
    --kp-tw-down: #16A34A;
    --kp-tw-down-soft: #F0FDF4;
    --kp-tw-down-border: #BBF7D0;
    --kp-warn-bg: #FFFBEB;
    --kp-warn-text: #B45309;
    --kp-warn-border: #FDE68A;
  }

  .stApp {
    background-color: var(--kp-bg-canvas);
    color: var(--kp-text-primary);
    font-family: "Noto Sans TC", "Microsoft JhengHei", "Segoe UI", system-ui, sans-serif;
  }

  .block-container {
    max-width: 1240px;
    padding-top: 1.2rem;
    padding-bottom: 2.8rem;
  }

  .kp-num { font-variant-numeric: tabular-nums; }

  .kp-banner {
    background: var(--kp-bg-header);
    color: #F8FAFC;
    padding: 16px 22px;
    border-radius: 14px;
    margin-bottom: 16px;
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
  }
  .kp-banner h1 {
    margin: 0;
    font-size: 20px;
    font-weight: 700;
    color: #F8FAFC;
    line-height: 1.3;
  }
  .kp-banner-sub {
    margin: 3px 0 0;
    font-size: 12.5px;
    color: #CBD5E1;
  }
  .kp-banner-tag {
    display: inline-block;
    padding: 4px 11px;
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.12);
    border: 1px solid rgba(255, 255, 255, 0.22);
    color: #E2E8F0;
    font-size: 12px;
    font-weight: 600;
  }

  .kp-card {
    background: var(--kp-bg-surface);
    border: 1px solid var(--kp-border);
    border-radius: 14px;
    padding: 18px 20px;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
    margin-bottom: 14px;
  }

  .kp-hero-head {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: flex-start;
    gap: 12px;
  }
  .kp-hero-title {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }
  .kp-hero-title h2 {
    margin: 0;
    font-size: 23px;
    font-weight: 800;
    color: var(--kp-text-primary);
  }
  .kp-ticker-badge {
    background: var(--kp-bg-header);
    color: #F8FAFC;
    padding: 3px 10px;
    border-radius: 6px;
    font-weight: 700;
    font-size: 14px;
  }
  .kp-meta {
    margin: 6px 0 0;
    font-size: 12.5px;
    color: var(--kp-text-muted);
    line-height: 1.5;
  }
  .kp-price-box { text-align: right; }
  .kp-price-main { font-size: 30px; font-weight: 800; line-height: 1.15; }
  .kp-price-delta { font-size: 14px; font-weight: 700; margin-top: 2px; }
  .dir-up { color: var(--kp-tw-up); }
  .dir-down { color: var(--kp-tw-down); }
  .dir-flat { color: var(--kp-text-muted); }

  .kp-pill {
    display: inline-flex;
    align-items: center;
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 600;
    line-height: 1.4;
  }
  .kp-pill-neutral { background: var(--kp-bg-subtle); color: var(--kp-text-secondary); border: 1px solid var(--kp-border); }
  .kp-pill-info { background: var(--kp-accent-soft); color: var(--kp-accent); border: 1px solid var(--kp-accent-border); }
  .kp-pill-up { background: var(--kp-tw-up-soft); color: var(--kp-tw-up); border: 1px solid var(--kp-tw-up-border); }
  .kp-pill-down { background: var(--kp-tw-down-soft); color: var(--kp-tw-down); border: 1px solid var(--kp-tw-down-border); }
  .kp-pill-warn { background: var(--kp-warn-bg); color: var(--kp-warn-text); border: 1px solid var(--kp-warn-border); }

  .kp-signals {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-top: 14px;
  }

  .kp-kpi-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 10px;
    margin-top: 14px;
  }
  .kp-kpi-tile {
    background: var(--kp-bg-canvas);
    border: 1px solid var(--kp-border);
    border-radius: 10px;
    padding: 12px 14px;
  }
  .kp-kpi-label { font-size: 12px; color: var(--kp-text-muted); }
  .kp-kpi-val { font-size: 18px; font-weight: 700; margin: 4px 0; color: var(--kp-text-primary); }
  .kp-kpi-sub { font-size: 12px; color: var(--kp-text-secondary); line-height: 1.45; }

  .kp-zone-item {
    border: 1px solid var(--kp-border);
    border-left: 4px solid var(--kp-border-strong);
    border-radius: 10px;
    padding: 13px 15px;
    background: var(--kp-bg-canvas);
    margin-bottom: 10px;
  }
  .kp-zone-item.role-RESISTANCE { border-left-color: var(--kp-tw-up); }
  .kp-zone-item.role-SUPPORT { border-left-color: var(--kp-tw-down); }
  .kp-zone-item.role-CURRENT_ZONE { border-left-color: var(--kp-accent); background: var(--kp-accent-soft); }

  .kp-zone-head {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
  }
  .kp-zone-price { font-size: 17px; font-weight: 800; color: var(--kp-text-primary); }
  .kp-zone-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
  .kp-zone-reasons {
    margin: 8px 0 0 18px;
    padding: 0;
    font-size: 13px;
    color: var(--kp-text-secondary);
    line-height: 1.55;
  }
  .kp-zone-reasons li { margin-bottom: 3px; }

  .kp-struct-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
    gap: 12px;
  }
  .kp-struct-box {
    background: var(--kp-bg-canvas);
    border: 1px solid var(--kp-border);
    border-radius: 10px;
    padding: 14px 16px;
    font-size: 13px;
    line-height: 1.6;
  }
  .kp-struct-box h4 {
    margin: 0 0 8px;
    font-size: 14.5px;
    font-weight: 700;
    color: var(--kp-text-primary);
  }
  .kp-struct-box p { margin: 5px 0; color: var(--kp-text-secondary); }

  .kp-footer {
    margin-top: 18px;
    padding: 12px 16px;
    border-radius: 10px;
    background: var(--kp-bg-subtle);
    border: 1px solid var(--kp-border);
    font-size: 12px;
    color: var(--kp-text-muted);
    line-height: 1.6;
  }
</style>
"""
def _render_html(markup: str) -> None:
    """Render HTML via st.markdown with zero blank lines or leading indentation.

    Prevents CommonMark from interpreting 4+ space indented HTML lines after a
    blank line as a Markdown code block (<pre><code>).
    """
    clean = "\n".join(line.strip() for line in markup.splitlines() if line.strip())
    st.markdown(clean, unsafe_allow_html=True)


_render_html(CUSTOM_CSS)


# ---------------------------------------------------------------------------
# Formatting Helpers
# ---------------------------------------------------------------------------
def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _fmt(val: Any, digits: int = 2) -> str:
    if val is None:
        return "--"
    try:
        return f"{float(val):,.{digits}f}"
    except (TypeError, ValueError):
        return "--"


def _fmt_signed(val: Any, digits: int = 2, suffix: str = "") -> str:
    if val is None:
        return "--"
    try:
        num = float(val)
        sign = "+" if num > 0 else ""
        return f"{sign}{num:,.{digits}f}{suffix}"
    except (TypeError, ValueError):
        return "--"


# ---------------------------------------------------------------------------
# Cloud Secrets Helper (compatible with Streamlit Community Cloud & Docker env)
# ---------------------------------------------------------------------------
def get_secret(name: str) -> str:
    """Read optional secret from environment variables or st.secrets cleanly."""
    env_val = (os.environ.get(name) or "").strip()
    if env_val:
        return env_val
    try:
        if name in st.secrets:
            return str(st.secrets[name]).strip()
    except Exception:
        pass
    return ""


# Sync optional FINMIND_TOKEN from st.secrets into os.environ for data_fetcher
_fm_secret = get_secret("FINMIND_TOKEN")
if _fm_secret and not os.environ.get("FINMIND_TOKEN"):
    os.environ["FINMIND_TOKEN"] = _fm_secret


# ---------------------------------------------------------------------------
# Optional Friend Passcode Gate (configured via Secret APP_ACCESS_CODE)
# ---------------------------------------------------------------------------
def check_access_gate() -> bool:
    """Return True if unlocked or no APP_ACCESS_CODE secret is configured."""
    expected = get_secret("APP_ACCESS_CODE")
    if not expected:
        return True
    if st.session_state.get("kp_access_unlocked"):
        return True

    _render_html(
        """
        <div class="kp-banner">
          <div>
            <h1>📐 台股關鍵價位觀察工具</h1>
            <p class="kp-banner-sub">此分享空間已啟用親友存取通關碼保護</p>
          </div>
          <span class="kp-banner-tag">Private Share</span>
        </div>
        """
    )
    with st.form("access_gate_form"):
        entered = st.text_input("請輸入存取通關碼", type="password", placeholder="請輸入分享者提供的通關碼")
        submitted = st.form_submit_button("進入工具", type="primary")
        if submitted:
            if hmac.compare_digest(entered.strip(), expected):
                st.session_state["kp_access_unlocked"] = True
                st.rerun()
            else:
                st.error("通關碼不正確，請再確認一次。")
    return False


# ---------------------------------------------------------------------------
# Cloud-Cached Data Loaders
# ---------------------------------------------------------------------------
@st.cache_data(ttl=24 * 3600, show_spinner=False)
def get_catalog_cached() -> list[dict[str, str]]:
    return load_catalog(allow_network=False)


@st.cache_data(ttl=4 * 3600, max_entries=120, show_spinner=False)
def fetch_ohlcv_cached(query: str, refresh_nonce: int = 0) -> dict:
    return fetch_stock_ohlcv(query=query, force_refresh=(refresh_nonce > 0), allow_network=True)


# ---------------------------------------------------------------------------
# Plotly Interactive Candlestick + Key Price Zones + Volume Profile Chart
# ---------------------------------------------------------------------------
def build_key_price_figure(
    analysis: dict,
    show_zones: bool = True,
    show_bb: bool = True,
    show_ma20: bool = True,
    show_ma60: bool = True,
    show_ma240: bool = True,
    show_vp: bool = True,
) -> go.Figure:
    bars = analysis.get("chartBars") or []
    dates = [b["date"] for b in bars]
    opens = [b["open"] for b in bars]
    highs = [b["high"] for b in bars]
    lows = [b["low"] for b in bars]
    closes = [b["close"] for b in bars]
    vols_lots = [round((b.get("volume") or 0) / 1000.0, 1) for b in bars]
    ma20 = [b.get("ma20") for b in bars]
    ma60 = [b.get("ma60") for b in bars]
    ma240 = [b.get("ma240") for b in bars]
    bb_up = [b.get("bbUpper") for b in bars]
    bb_lo = [b.get("bbLower") for b in bars]

    cols = 2 if show_vp else 1
    col_widths = [0.84, 0.16] if show_vp else [1.0]
    fig = make_subplots(
        rows=2,
        cols=cols,
        shared_xaxes=True,
        shared_yaxes=True,
        column_widths=col_widths,
        row_heights=[0.77, 0.23],
        horizontal_spacing=0.012,
        vertical_spacing=0.035,
    )

    # 1. Bollinger Bands ±2σ ribbon
    if show_bb:
        fig.add_trace(
            go.Scatter(
                x=dates,
                y=bb_up,
                mode="lines",
                name="布林上軌 +2σ",
                line={"color": "#94A3B8", "width": 1, "dash": "dot"},
                hovertemplate="布林 +2σ: %{y:.2f}<extra></extra>",
                showlegend=False,
            ),
            row=1,
            col=1,
        )
        fig.add_trace(
            go.Scatter(
                x=dates,
                y=bb_lo,
                mode="lines",
                name="布林 ±2σ",
                line={"color": "#94A3B8", "width": 1, "dash": "dot"},
                fill="tonexty",
                fillcolor="rgba(148, 163, 184, 0.14)",
                hovertemplate="布林 -2σ: %{y:.2f}<extra></extra>",
            ),
            row=1,
            col=1,
        )

    # 2. Key Price Zones horizontal bands
    if show_zones:
        for z in (analysis.get("keyPriceZones") or []):
            role = z.get("role")
            if role == "RESISTANCE":
                fill_c = "rgba(220, 38, 38, 0.08)"
                line_c = "#DC2626"
            elif role == "SUPPORT":
                fill_c = "rgba(22, 163, 74, 0.09)"
                line_c = "#16A34A"
            else:
                fill_c = "rgba(37, 99, 235, 0.10)"
                line_c = "#2563EB"

            fig.add_hrect(
                y0=z["low"],
                y1=z["high"],
                fillcolor=fill_c,
                line_width=0,
                layer="below",
                row=1,
                col=1,
            )
            fig.add_hline(
                y=z["center"],
                line_dash="dash",
                line_width=1,
                line_color=line_c,
                opacity=0.72,
                annotation_text=f"{z['roleZh']} {z['low']:.1f}–{z['high']:.1f} ({z['strengthZh']})",
                annotation_position="top left",
                annotation_font={"size": 10.5, "color": line_c},
                row=1,
                col=1,
            )

    # 3. Taiwan-convention Candlestick (Red Up / Green Down)
    fig.add_trace(
        go.Candlestick(
            x=dates,
            open=opens,
            high=highs,
            low=lows,
            close=closes,
            name="日K",
            increasing_line_color="#DC2626",
            increasing_fillcolor="#DC2626",
            decreasing_line_color="#16A34A",
            decreasing_fillcolor="#16A34A",
            whiskerwidth=0.45,
        ),
        row=1,
        col=1,
    )

    # 4. Moving Averages
    if show_ma20:
        fig.add_trace(
            go.Scatter(
                x=dates,
                y=ma20,
                mode="lines",
                name="月線 MA20",
                line={"color": "#D97706", "width": 1.6},
                hovertemplate="月線 MA20: %{y:.2f}<extra></extra>",
            ),
            row=1,
            col=1,
        )
    if show_ma60:
        fig.add_trace(
            go.Scatter(
                x=dates,
                y=ma60,
                mode="lines",
                name="季線 MA60",
                line={"color": "#2563EB", "width": 1.8},
                hovertemplate="季線 MA60: %{y:.2f}<extra></extra>",
            ),
            row=1,
            col=1,
        )
    if show_ma240 and any(v is not None for v in ma240):
        fig.add_trace(
            go.Scatter(
                x=dates,
                y=ma240,
                mode="lines",
                name="年線 MA240",
                line={"color": "#7C3AED", "width": 1.6},
                hovertemplate="年線 MA240: %{y:.2f}<extra></extra>",
            ),
            row=1,
            col=1,
        )

    # 5. Daily Volume Bars (in 張)
    vol_colors = [
        "rgba(220, 38, 38, 0.52)" if c >= o else "rgba(22, 163, 74, 0.52)"
        for o, c in zip(opens, closes)
    ]
    fig.add_trace(
        go.Bar(
            x=dates,
            y=vols_lots,
            name="成交量 (張)",
            marker_color=vol_colors,
            hovertemplate="成交量: %{y:,.0f} 張<extra></extra>",
            showlegend=False,
        ),
        row=2,
        col=1,
    )

    # 6. Right-side Volume Profile Histogram
    vp = analysis.get("volumeProfile") or {}
    vp_bins = vp.get("bins") or []
    if show_vp and vp_bins:
        vpoc_idx = (vp.get("vpoc") or {}).get("index", -1)
        val_p = vp.get("val")
        vah_p = vp.get("vah")
        vp_y = [bn["center"] for bn in vp_bins]
        vp_x = [round((bn.get("volume") or 0) / 1000.0, 0) for bn in vp_bins]
        vp_custom = [bn.get("sharePct", 0.0) for bn in vp_bins]
        vp_colors = []
        for bn in vp_bins:
            if bn["index"] == vpoc_idx:
                vp_colors.append("rgba(37, 99, 235, 0.78)")
            elif val_p is not None and vah_p is not None and val_p <= bn["center"] <= vah_p:
                vp_colors.append("rgba(37, 99, 235, 0.30)")
            else:
                vp_colors.append("rgba(100, 116, 139, 0.28)")

        fig.add_trace(
            go.Bar(
                x=vp_x,
                y=vp_y,
                orientation="h",
                name="成交量分布 (VP)",
                marker_color=vp_colors,
                customdata=vp_custom,
                hovertemplate="價位 %{y:.2f}<br>估算量 %{x:,.0f} 張 (%{customdata:.1f}%)<extra></extra>",
                showlegend=False,
            ),
            row=1,
            col=2,
        )
        fig.update_xaxes(showticklabels=False, showgrid=False, zeroline=False, title_text="成交量分布", title_font={"size": 11, "color": "#475569"}, row=1, col=2)
        fig.update_yaxes(showticklabels=False, showgrid=False, row=1, col=2)
        fig.update_xaxes(visible=False, row=2, col=2)
        fig.update_yaxes(visible=False, row=2, col=2)

    # Clean sparse X-axis date ticks (no weekend/holiday gaps or right-edge overlap)
    step = max(1, len(dates) // 7)
    tick_vals = list(dates[::step])
    if dates and tick_vals[-1] != dates[-1]:
        last_idx = dates.index(tick_vals[-1])
        if (len(dates) - 1) - last_idx < max(1, step // 2):
            tick_vals[-1] = dates[-1]
        else:
            tick_vals.append(dates[-1])

    fig.update_xaxes(
        type="category",
        rangeslider_visible=False,
        tickmode="array",
        tickvals=tick_vals,
        ticktext=[d[2:] for d in tick_vals],
        showgrid=False,
        row=1,
        col=1,
    )
    fig.update_xaxes(
        type="category",
        tickmode="array",
        tickvals=tick_vals,
        ticktext=[d[2:] for d in tick_vals],
        showgrid=False,
        row=2,
        col=1,
    )
    fig.update_yaxes(gridcolor="#E2E8F0", tickfont={"size": 11, "color": "#475569"}, row=1, col=1)
    fig.update_yaxes(gridcolor="#F1F5F9", tickfont={"size": 10, "color": "#64748B"}, title_text="量(張)", title_font={"size": 10.5}, row=2, col=1)

    fig.update_layout(
        height=540,
        margin={"l": 12, "r": 12, "t": 24, "b": 16},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        hovermode="x unified",
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.01,
            "xanchor": "left",
            "x": 0,
            "font": {"size": 11.5},
        },
        bargap=0.12,
    )
    return fig


# ---------------------------------------------------------------------------
# HTML Card Renderers
# ---------------------------------------------------------------------------
def render_hero_card(analysis: dict) -> None:
    st_info = analysis["stock"]
    q = analysis["quote"]
    src = analysis.get("source") or {}
    ind = analysis["indicators"]
    ma20 = ind.get("ma20") or {}
    ma60 = ind.get("ma60") or {}
    wbb = ind.get("weeklyBB") or {}
    vpoc = (analysis.get("volumeProfile") or {}).get("vpoc")
    phl = ind.get("priorHighLow") or {}

    market_label = "上櫃 TPEx" if st_info.get("market") == "OTC" else "上市 TWSE"
    adj_note = "已還原除權息" if src.get("priceAdjusted") else "⚠ 未還原除權息（備援資料源）"
    cache_note = "快取資料" if src.get("fromCache") else "即時更新"

    dir_cls = "dir-up" if q["dayChange"] > 0 else ("dir-down" if q["dayChange"] < 0 else "dir-flat")

    sig_html_parts = []
    for s in (analysis.get("activeSignals") or []):
        kind = s.get("kind")
        cls = "kp-pill-neutral"
        if kind == "BULL_STRUCTURE":
            cls = "kp-pill-up"
        elif kind == "BEAR_STRUCTURE":
            cls = "kp-pill-down"
        elif kind == "LEFT_SIDE_EXTREME":
            cls = "kp-pill-info"
        elif kind == "OVEREXTENDED_EXTREME":
            cls = "kp-pill-warn"
        sig_html_parts.append(
            f'<span class="kp-pill {cls}" title="{_esc(s.get("detail"))}">{_esc(s.get("badge"))}</span>'
        )
    signals_html = "".join(sig_html_parts)

    def _ma_sub(m: dict) -> str:
        if m.get("lastCrossDate"):
            act = "突破" if m.get("lastCrossType") == "BREAKOUT" else "跌破"
            days = (m.get("barsSinceCross") or 0) + 1
            return f"{act}於 {m['lastCrossDate']}（已 {days} 日）"
        return "維持原趨勢區間"

    ma20_dir = "dir-up" if ma20.get("position") == "ABOVE" else "dir-down"
    ma60_dir = "dir-up" if ma60.get("position") == "ABOVE" else "dir-down"
    vpoc_text = f"{_fmt(vpoc['low'])}–{_fmt(vpoc['high'])}" if vpoc else "--"
    oh_text = _fmt(phl["nearestOverheadHigh"]["price"]) if phl.get("nearestOverheadHigh") else _fmt(q.get("windowHigh"))
    ul_text = _fmt(phl["nearestUnderlyingLow"]["price"]) if phl.get("nearestUnderlyingLow") else _fmt(q.get("windowLow"))

    html_block = f"""
    <div class="kp-card">
      <div class="kp-hero-head">
        <div>
          <div class="kp-hero-title">
            <span class="kp-ticker-badge kp-num">{_esc(st_info['ticker'])}</span>
            <h2>{_esc(st_info['name'])}</h2>
            <span class="kp-pill kp-pill-info">{_esc(market_label)}</span>
            <span class="kp-pill kp-pill-neutral">{_esc(analysis['windowLabel'])} · {analysis['barsCount']} 交易日</span>
          </div>
          <p class="kp-meta">
            資料截至：<strong>{_esc(analysis['asOf'])}</strong>｜來源：{_esc(src.get('sourceLabel') or '--')}（{_esc(adj_note)} · {_esc(cache_note)}）
          </p>
        </div>
        <div class="kp-price-box">
          <div class="kp-price-main kp-num {dir_cls}">{_fmt(q['close'])}</div>
          <div class="kp-price-delta kp-num {dir_cls}">{_fmt_signed(q['dayChange'])} ({_fmt_signed(q['dayChangePct'], 2, '%')})</div>
        </div>
      </div>

      <div class="kp-signals">{signals_html}</div>

      <div class="kp-kpi-grid">
        <div class="kp-kpi-tile">
          <div class="kp-kpi-label">月線（MA20）位置與最新穿越</div>
          <div class="kp-kpi-val kp-num">{_fmt(ma20.get('value'))} <small class="{ma20_dir}">({_fmt_signed(ma20.get('biasPct'), 2, '%')})</small></div>
          <div class="kp-kpi-sub">{_esc(_ma_sub(ma20))}</div>
        </div>
        <div class="kp-kpi-tile">
          <div class="kp-kpi-label">季線（MA60）位置與最新穿越</div>
          <div class="kp-kpi-val kp-num">{_fmt(ma60.get('value'))} <small class="{ma60_dir}">({_fmt_signed(ma60.get('biasPct'), 2, '%')})</small></div>
          <div class="kp-kpi-sub">{_esc(_ma_sub(ma60))}</div>
        </div>
        <div class="kp-kpi-tile">
          <div class="kp-kpi-label">週線布林通道 ±2σ（長期統計位置）</div>
          <div class="kp-kpi-val kp-num">Z = {_fmt_signed(wbb.get('zScore'), 2)}σ</div>
          <div class="kp-kpi-sub kp-num">下軌 {_fmt(wbb.get('lower'))} ｜ 中軌 {_fmt(wbb.get('mid'))} ｜ 上軌 {_fmt(wbb.get('upper'))}</div>
        </div>
        <div class="kp-kpi-tile">
          <div class="kp-kpi-label">成交密集核心（VPOC）與前高／前低</div>
          <div class="kp-kpi-val kp-num">{_esc(vpoc_text)}</div>
          <div class="kp-kpi-sub kp-num">前高 {_esc(oh_text)} ｜ 前低 {_esc(ul_text)}</div>
        </div>
      </div>
    </div>
    """
    _render_html(html_block)


def render_zones_card(analysis: dict) -> None:
    zones = analysis.get("keyPriceZones") or []
    items_html = []
    for z in zones:
        role = z.get("role") or "CURRENT_ZONE"
        role_cls = "kp-pill-up" if role == "RESISTANCE" else ("kp-pill-down" if role == "SUPPORT" else "kp-pill-info")
        str_cls = "kp-pill-warn" if z.get("strength") == "STRONG" else "kp-pill-neutral"
        tags_html = "".join(f'<span class="kp-pill kp-pill-neutral">{_esc(t)}</span>' for t in (z.get("tags") or []))
        reasons_html = "".join(f"<li>{_esc(r)}</li>" for r in (z.get("reasons") or []))
        items_html.append(
            f"""
            <div class="kp-zone-item role-{_esc(role)}">
              <div class="kp-zone-head">
                <div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px">
                  <span class="kp-pill {role_cls}">{_esc(z.get('roleZh'))}</span>
                  <span class="kp-zone-price kp-num">{_fmt(z.get('low'))} – {_fmt(z.get('high'))}</span>
                  <span class="kp-pill {str_cls}">強度：{_esc(z.get('strengthZh'))}（{int(z.get('factorCount') or 1)} 因子匯聚）</span>
                </div>
                <span class="kp-num" style="font-weight:700;font-size:13px;color:#334155">距現價 {_fmt_signed(z.get('distancePct'), 2, '%')}</span>
              </div>
              <div class="kp-zone-tags">{tags_html}</div>
              <ul class="kp-zone-reasons">{reasons_html}</ul>
            </div>
            """
        )

    body = "".join(items_html) if items_html else '<p class="kp-meta">目前沒有可計算的關鍵價位帶。</p>'
    _render_html(
        f"""
        <div class="kp-card">
          <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-bottom:12px">
            <div>
              <h3 style="margin:0;font-size:16.5px">關鍵價位帶與數學依據理由（多重匯聚排序）</h3>
              <p class="kp-meta">自動合併 ±2.6% 範圍內的重疊因子（歷史成交密集區、波段高低、月／季／年線、週線布林 ±2σ、未回補缺口、前高前低）</p>
            </div>
            <span class="kp-pill kp-pill-neutral">Impact ≠ Recommendation</span>
          </div>
          {body}
        </div>
        """
    )


def render_structure_details(analysis: dict) -> None:
    ind = analysis["indicators"]
    phl = ind.get("priorHighLow") or {}
    gaps = ind.get("unfilledGaps") or []
    dbb = ind.get("dailyBB") or {}
    wbb = ind.get("weeklyBB") or {}

    bh_txt = phl["breakoutPriorHigh"]["summary"] if phl.get("breakoutPriorHigh") else "近 15 日無新突破前高事件。"
    bl_txt = phl["breakdownPriorLow"]["summary"] if phl.get("breakdownPriorLow") else "近 15 日無新跌破前低事件。"
    oh_txt = (
        f"{_fmt(phl['nearestOverheadHigh']['price'])}（{phl['nearestOverheadHigh']['date']}）"
        if phl.get("nearestOverheadHigh")
        else "已創區間新高"
    )
    ul_txt = (
        f"{_fmt(phl['nearestUnderlyingLow']['price'])}（{phl['nearestUnderlyingLow']['date']}）"
        if phl.get("nearestUnderlyingLow")
        else "已觸區間新低"
    )
    gaps_txt = (
        "；".join(
            f"{g['date']} {'向上' if g['direction'] == 'UP' else '向下'}缺口 {_fmt(g['low'])}–{_fmt(g['high'])} ({g['gapPct']}%)"
            for g in gaps
        )
        if gaps
        else "觀察區間內無未回補 ≥2% 跳空缺口。"
    )

    _render_html(
        f"""
        <div class="kp-card">
          <h3 style="margin:0 0 12px;font-size:16.5px">均線穿越與前高／前低結構檢核明細</h3>
          <div class="kp-struct-grid">
            <div class="kp-struct-box">
              <h4>突破／跌破月線與季線追蹤</h4>
              <p>{_esc((ind.get('ma20') or {}).get('summary') or '--')}</p>
              <p>{_esc((ind.get('ma60') or {}).get('summary') or '--')}</p>
              <p class="kp-num">半年線 MA120：{_fmt(ind.get('ma120'))}｜年線 MA240：{_fmt(ind.get('ma240'))}</p>
            </div>
            <div class="kp-struct-box">
              <h4>突破／跌破前高與前低檢核</h4>
              <p>{_esc(bh_txt)}</p>
              <p>{_esc(bl_txt)}</p>
              <p class="kp-num">最近上方前高：{_esc(oh_txt)}<br>最近下方前低：{_esc(ul_txt)}</p>
            </div>
            <div class="kp-struct-box">
              <h4>布林通道 ±2σ 與未回補跳空缺口</h4>
              <p class="kp-num">日線 BB(20)：{_fmt(dbb.get('lower'))} / {_fmt(dbb.get('mid'))} / {_fmt(dbb.get('upper'))}（Z={_fmt_signed(dbb.get('zScore'), 2)}σ）</p>
              <p class="kp-num">週線 BB(20W)：{_fmt(wbb.get('lower'))} / {_fmt(wbb.get('mid'))} / {_fmt(wbb.get('upper'))}（Z={_fmt_signed(wbb.get('zScore'), 2)}σ）</p>
              <p>{_esc(gaps_txt)}</p>
            </div>
          </div>
        </div>
        """
    )


# ---------------------------------------------------------------------------
# Main Application
# ---------------------------------------------------------------------------
def main() -> None:
    if not check_access_gate():
        return

    _render_html(
        """
        <div class="kp-banner">
          <div>
            <h1>📐 台股關鍵價位觀察工具</h1>
            <p class="kp-banner-sub">100% 確定性六維度數學計算 · 支援全台灣上市／上櫃個股與 ETF · 僅作價位觀察，不構成買賣建議</p>
          </div>
          <span class="kp-banner-tag">台股慣例：紅漲綠跌</span>
        </div>
        """
    )

    catalog = get_catalog_cached()
    options = [f"{it['ticker']} {it['name']}（{'上櫃' if it['market'] == 'OTC' else '上市'}）" for it in catalog]
    ticker_to_idx = {it["ticker"]: idx for idx, it in enumerate(catalog)}

    if "kp_selected_ticker" not in st.session_state:
        st.session_state["kp_selected_ticker"] = "2330"
    if "kp_stock_select" not in st.session_state:
        st.session_state["kp_stock_select"] = options[ticker_to_idx.get(st.session_state["kp_selected_ticker"], 0)]
    if "kp_manual_query" not in st.session_state:
        st.session_state["kp_manual_query"] = ""
    if "kp_refresh_nonce" not in st.session_state:
        st.session_state["kp_refresh_nonce"] = {}
    if "kp_last_refresh_ts" not in st.session_state:
        st.session_state["kp_last_refresh_ts"] = 0.0

    # Neutral benchmark quick-pick bar
    st.caption("快速切換台股代表標的：")
    qcols = st.columns(len(FEATURED_BENCHMARKS))
    for col, bench in zip(qcols, FEATURED_BENCHMARKS):
        with col:
            if st.button(f"{bench['ticker']} {bench['name']}", key=f"qb_{bench['ticker']}", use_container_width=True):
                st.session_state["kp_selected_ticker"] = bench["ticker"]
                if bench["ticker"] in ticker_to_idx:
                    st.session_state["kp_stock_select"] = options[ticker_to_idx[bench["ticker"]]]
                st.session_state["kp_manual_query"] = ""
                st.rerun()

    # Main query controls
    c1, c2, c3, c4 = st.columns([3.2, 1.5, 1.4, 1.1])
    with c1:
        selected_label = st.selectbox(
            "搜尋台股代號或公司簡稱（可直接在框內輸入篩選）",
            options=options,
            key="kp_stock_select",
        )
        chosen_ticker = selected_label.split(" ", 1)[0]
        if chosen_ticker != st.session_state["kp_selected_ticker"]:
            st.session_state["kp_selected_ticker"] = chosen_ticker

    with c2:
        manual_query = st.text_input(
            "或手動輸入新上市代號",
            placeholder="選填，如 2330 / 2317",
            key="kp_manual_query",
        ).strip()

    with c3:
        window_choice = st.radio(
            "觀察期間",
            options=["1y", "6m"],
            format_func=lambda w: "近一年（1Y）" if w == "1y" else "近半年（6M）",
            horizontal=True,
        )

    with c4:
        st.write("")
        st.write("")
        force_btn = st.button("🔄 重抓日K", use_container_width=True, help="略過雲端快取重新抓取最新公開日K（冷卻 30 秒）")

    active_query = manual_query if manual_query else st.session_state["kp_selected_ticker"]

    if force_btn:
        now = time.time()
        elapsed = now - float(st.session_state.get("kp_last_refresh_ts") or 0.0)
        if elapsed < 30.0:
            st.toast(f"請稍候 {int(30 - elapsed) + 1} 秒再重新抓取，避免觸發外部免費資料源限流。")
        else:
            nonce_map = dict(st.session_state.get("kp_refresh_nonce") or {})
            nonce_map[active_query] = nonce_map.get(active_query, 0) + 1
            st.session_state["kp_refresh_nonce"] = nonce_map
            st.session_state["kp_last_refresh_ts"] = now

    nonce = (st.session_state.get("kp_refresh_nonce") or {}).get(active_query, 0)

    # Fetch & Analyze
    try:
        with st.spinner(f"正在載入「{active_query}」日K資料並計算六維度關鍵價位..."):
            fetched = fetch_ohlcv_cached(active_query, refresh_nonce=nonce)
            analysis = analyze_key_prices(
                bars_full=fetched["bars"],
                stock_info=fetched["stock"],
                window=window_choice,
                source_meta={
                    "sourceLabel": fetched.get("sourceLabel"),
                    "priceAdjusted": fetched.get("priceAdjusted"),
                    "fetchedAt": fetched.get("fetchedAt"),
                    "fromCache": fetched.get("fromCache"),
                    "isStaleFallback": fetched.get("isStaleFallback", False),
                },
            )
    except ValueError as exc:
        st.warning(str(exc))
        return
    except Exception as exc:
        st.error(f"資料抓取或計算失敗：{exc}")
        st.info("提示：雲端免費資料源偶有尖峰限流，請稍待數秒後重新點擊「重抓日K」，或切換其他標的測試。")
        return

    if fetched.get("isStaleFallback"):
        st.warning("外部免費資料源暫時忙碌，目前先顯示先前暫存的歷史日K快照；稍後可點選「重抓日K」更新。")

    # 1. Hero & KPI Card
    render_hero_card(analysis)

    # 2. Interactive Chart Card
    with st.container(border=True):
        st.markdown("#### 日 K 線 × 關鍵價位帶 × 右側成交量分布（Volume Profile）")
        st.caption("台股慣例紅漲綠跌 · 游標移至 K 線可檢視每日開高低收、成交量（張）與均線數值")
        tcols = st.columns(6)
        show_zones = tcols[0].checkbox("關鍵價位帶", value=True)
        show_bb = tcols[1].checkbox("布林 ±2σ", value=True)
        show_ma20 = tcols[2].checkbox("月線 (MA20)", value=True)
        show_ma60 = tcols[3].checkbox("季線 (MA60)", value=True)
        show_ma240 = tcols[4].checkbox("年線 (MA240)", value=True)
        show_vp = tcols[5].checkbox("成交量分布", value=True)

        fig = build_key_price_figure(
            analysis,
            show_zones=show_zones,
            show_bb=show_bb,
            show_ma20=show_ma20,
            show_ma60=show_ma60,
            show_ma240=show_ma240,
            show_vp=show_vp,
        )
        st.plotly_chart(
            fig,
            use_container_width=True,
            config={"displayModeBar": True, "scrollZoom": False, "displaylogo": False},
        )

    # 3. Key Price Zones Card
    render_zones_card(analysis)

    # 4. Structural Details Card
    render_structure_details(analysis)

    # 5. Methodology Expander & Disclaimer
    with st.expander("📖 六大確定性關鍵價位維度說明"):
        st.markdown(
            textwrap.dedent(
                """
                1. **歷史成交密集區（Volume Profile，日線估算 `[ESTIMATE]`）**：計算觀察區間最大量核心帶（VPOC）、70% 核心成交帶（VAL–VAH）與前三大高量節點（HVN）。
                2. **波段轉折支撐／壓力聚類（Swing Pivot Clustering）**：偵測波段局部高低點並以 ±3% 聚類，列出實際測試次數與發生日期。
                3. **統計極端與均線位階**：日線與週線 Bollinger Bands ±2σ（含 Z-Score）、半年線（MA120）、年線（MA240）與區間高低點。
                4. **未回補跳空缺口（Unfilled Gaps ≥ 2%）**：標記尚未回補的向上／向下跳空缺口帶。
                5. **突破（跌破）前高（前低）**：偵測近 15 個交易日是否站上前高（前高轉支撐）或跌破前低（前低轉壓力），並標出最近上方待突破前高與下方防守前低。
                6. **突破（跌破）月線（MA20）、季線（MA60）**：精準追蹤最新一次向上突破／向下跌破月線與季線之日期、維持天數、均線斜率與乖離率。

                所有候選價位會自動以 **±2.6%** 進行多重匯聚聚類（Confluence），收斂為最具參考價值的上方壓力帶、現價匯聚帶與下方支撐帶。
                """
            ).strip()
        )

    _render_html(
        f"""
        <div class="kp-footer">
          <strong>免責與治理聲明：</strong>{_esc(analysis['governanceNote'])}
          本工具採純公開市場行情計算，不儲存任何個人投資組合或觀察筆記；投資決策請務必自行評估基本面與風險。
        </div>
        """
    )


if __name__ == "__main__":
    main()
