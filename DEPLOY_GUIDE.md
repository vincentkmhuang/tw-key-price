# Streamlit Community Cloud 親友分享部署指南（完全免費・免綁信用卡）

本資料夾（`deploy/key-price-hf-space/`）已完整抽離並通過安全清理稽核，**不含任何個人持股、研究卡片、觀察筆記或 API 金鑰**，可直接獨立部署至 **Streamlit Community Cloud**（免費方案）。

---

## 一、三步驟正式上線（約 3 分鐘）

### 步驟 1：在 GitHub 建立一個全新的「公開（Public）」空專案
1. 登入你的 GitHub（`https://github.com/new`）。
2. **Repository name** 填一個好記的名字，例如 `tw-key-price`。
3. 權限選 **Public**（公開專案才能讓朋友免登入帳號直接開啟工具網址；**請放心，這包程式碼不含任何個人私密資料**）。
4. 下方 README / `.gitignore` 都**不要勾選**，保持完全空白，按 **Create repository**。

### 步驟 2：把本資料夾內容推送到新 GitHub 專案
- **最省事做法**：把剛建好的 GitHub 專案網址（例如 `https://github.com/<你的帳號>/tw-key-price.git`）交給 AI，由 AI 直接幫你一鍵推送上去（零手動操作、不影響主專案）。
- 或手動在 GitHub 網頁點 **uploading an existing file** 上傳本資料夾內全部檔案與子資料夾。

### 步驟 3：在 Streamlit Community Cloud 一鍵部署
1. 前往 [share.streamlit.io](https://share.streamlit.io/)，點 **Continue with GitHub** 登入。
2. 點右上角 **Create app** → **Deploy a public app from GitHub**。
3. 依序選擇：
   - **Repository**：選剛建立的 `tw-key-price`
   - **Branch**：`main`
   - **Main file path**：`app.py`
   - **App URL（選填）**：可自訂好記網址，例如 `tw-key-price.streamlit.app`
4. 點 **Deploy!**，等待約 **2 分鐘** 安裝完成，就會看到「📐 台股關鍵價位觀察工具」正式上線，把網址傳給朋友就能直接使用！

---

## 二、選用安全與穩定度強化（App Secrets）

上線後可於右下角 **Manage app → ⋮ → Settings → Secrets** 貼入以下選填設定（TOML 格式，皆非必填）：

```toml
# 選填 1：若想加上親友通關碼（公開網址但須輸入密碼才能進入）
APP_ACCESS_CODE = "你的親友通關碼"

# 選填 2：若親友使用量大，可填入 FinMind 免費帳號 Token（備援額度 300 -> 600 次/小時）
FINMIND_TOKEN = "你的FinMind免費Token"
```

---

## 三、免費雲端休眠說明

- Streamlit Community Cloud 免費方案在連續約 **12 小時** 無人造訪時會自動進入休眠。
- 下次朋友點開網址時，按一下頁面中央的 **Yes, get this app back up!**，約 20～30 秒即可自動喚醒。
