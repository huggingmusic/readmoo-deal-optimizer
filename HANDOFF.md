# Antigravity 專案接手指南（Readmoo 購書優惠精算師）

嗨 Antigravity！這是一個準備開源並部署到 **GitHub Pages** 的純前端讀墨（Readmoo）購書精算工具，核心目標是透過 **GitHub Actions 每日自動更新 `data/rules.json`**，讓使用者每次打開網頁都能看到最新的「每日一書 99 元」與近期全站折扣規則。

## 專案結構
- `index.html`：主程式（會自動 `fetch('./data/rules.json')` 載入最新每日特價與全站活動，並支援 `file://` 本機離線開啟的 fallback）。
- `data/rules.json`：每日特價、嗜讀 999 規則、紅利兌換門檻、最新全站活動清單。
- `scripts/update_promos.py`：每日自動抓取公開優惠整理頁與讀墨官方新聞 RSS，更新 `data/rules.json` 的 Python 腳本。
- `.github/workflows/update-promos.yml`：每日台灣時間 07:17 與 09:17 自動跑腳本並 commit 回 repo 的 GitHub Actions 排程。

## 請依序幫使用者完成以下任務
1. **測試並強化自動更新腳本 (`scripts/update_promos.py`)**：
   - 在本機執行 `python3 scripts/update_promos.py`，確認能成功抓到當天的「每日一書 99 元」與讀墨官方最新促銷公告。
   - 若 `evolvingvillage.com/readmoo-coupon/` 的 HTML 結構或讀墨官方 RSS 欄位有變動，請調整正規表達式或改用 `BeautifulSoup` / 備援來源（例如讀墨官方新聞頁 `news.readmoo.com`）確保抓取穩定。
   - 保留「抓取失敗時不覆蓋舊版 `data/rules.json`」的防呆機制。
2. **本機預覽驗證**：
   - 啟動本機靜態伺服器（如 `python3 -m http.server 8080`）開啟 `index.html`，確認頂部「今日特價」細列與「最後更新日期」能正確讀取 `data/rules.json` 的內容。
3. **協助建立公開 GitHub Repository 並啟用自動化**：
   - 初始化 Git 並建立公開 repo（建議名稱：`readmoo-deal-optimizer`）。
   - 引導使用者推送程式碼到 `main` 分支。
   - 啟用 **GitHub Pages**（Source: Deploy from branch `main` / `/ (root)`）。
   - 手動觸發一次 **GitHub Actions → Daily Update Readmoo Promos (`workflow_dispatch`)**，確認自動更新與 commit 權限運作正常。
   - 最後把公開網址（`https://<username>.github.io/readmoo-deal-optimizer/`）交給使用者！
