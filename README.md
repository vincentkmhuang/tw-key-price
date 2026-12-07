# 📐 台股關鍵價位觀察工具（Taiwan Key Price Analyzer）

100% 確定性數學計算的台股關鍵價位觀察工具，支援全台灣上市（TWSE）與上櫃（TPEx）個股及 ETF，專為 **Streamlit Community Cloud** 免費雲端分享打造。

## 六大確定性觀察維度

1. **歷史成交密集區（Volume Profile，日線估算 `[ESTIMATE]`）**：最大量核心帶（VPOC）、70% 核心成交帶（VAL–VAH）與高量節點（HVN）。
2. **波段轉折支撐／壓力聚類（Swing Pivot Clustering）**：±3% 聚類並標記歷史測試次數與發生日期。
3. **統計極端與均線位階**：日線／週線布林通道 ±2σ（含 Z-Score）、月線（MA20）、季線（MA60）、半年線（MA120）、年線（MA240）。
4. **未回補跳空缺口（Unfilled Gaps ≥ 2%）**：標記向上支撐缺口與向下壓力缺口。
5. **突破／跌破前高與前低**：偵測近 15 個交易日之角色互換與最近上方壓力／下方防守價位。
6. **突破／跌破月線與季線追蹤**：記錄最新一次穿越日期、維持天數、均線斜率與乖離率。

所有因子自動以 ±2.6% 進行多重匯聚聚類（Confluence），產出上方壓力帶、現價匯聚帶與下方支撐帶。

## 雲端 4 層免費日 K 備援管線

1. `yfinance`（優先取得還原權息日 K）
2. Yahoo Finance Chart API（`query1`／`query2` 自動輪詢）
3. FinMind 免費公開 REST API（海外雲端穩定備援，支援選填 `FINMIND_TOKEN` 提高免費額度）
4. 官方 TWSE／TPEx 月度日 K 端點＋過期暫存緊急回退

## 可選 Secrets 設定（Streamlit App Settings → Secrets）

| 變數名稱 | 是否必填 | 用途 |
|---|---|---|
| `APP_ACCESS_CODE` | 選填 | 若有設定，開啟網頁時會要求輸入親友通關碼；未設定則免密碼直接使用。 |
| `FINMIND_TOKEN` | 選填 | FinMind 免費帳號 Token，可將雲端備援額度由 300 次／小時提升至 600 次／小時。 |

## 免責聲明

本工具為純數學與歷史量能統計觀察工具，不構成任何投資或買賣建議（`Impact ≠ Recommendation`），亦不儲存任何個人投資組合或觀察筆記。
