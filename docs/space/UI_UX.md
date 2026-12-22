# Space UI/UX 雙模式重構交付

> 本頁記錄 2026-12-02 的初版雙模式操作。列表優先、互動區與返回視角的最終修正見 [MAP_NAVIGATION.md](MAP_NAVIGATION.md)。

驗證日期：2026-12-02（Asia/Taipei）。本階段只重構 `www/space/` 公開操作流程與對應瀏覽器測試；沒有改資料庫結構、正式目錄、Space API、`spaces.id`、Booking／Course 契約或共用登入。

## 操作架構

- 首頁預設「平面圖模式」，可切換「列表模式」。兩者共用同一份搜尋文字、樓層、用途、容量、目前選取空間及 API 資料。
- 六層快速按鈕與樓層下拉選單同步。搜尋精確編號（含 203、204、241）會跨樓層尋找、切換正確樓層、開啟唯一詳細面板並在主圖定位。
- 官方平面圖不再覆蓋大量藍色圖釘，也不再附整排房號按鈕。所有已確認位置保留透明 31 px 互動區；懸停才顯示提示，選取只顯示不遮字的橘色空心圓環。
- 列表卡片與主圖點擊都開啟同一個詳細面板。桌面為右側 sticky panel；860 px 以下改成內容下方可關閉面板。
- 詳細面板含編號、名稱、樓層、用途、容量、狀態、設備、照片、360°、借用狀態、官方來源與管理操作，不再重複整張樓層圖。
- 篩選排除目前選取空間時，詳細資料不會突然消失；畫面提示原因並提供「清除篩選並顯示」。切回另一模式仍保留合理狀態。

## 局部位置預覽

局部預覽直接使用詳細 API 回傳的 `floor_plan.plan_url`、`marker_x`、`marker_y`，與主互動圖及管理員座標編輯共用資料，不建立第二套座標。

桌面預覽把官方原圖等比例放大至容器寬度 2.8 倍，依百分比座標計算：

```text
left = clamp(stageWidth / 2 - markerX * mapWidth, stageWidth - mapWidth, 0)
top  = clamp(stageHeight / 2 - markerY * mapHeight, stageHeight - mapHeight, 0)
```

因此一般位置會落在預覽中央；靠近邊緣時裁切會貼齊圖面邊界，避免大片空白。圖片保持原始長寬比，橘色空心圓環使用同一百分比座標且不顯示覆蓋官方編號的文字泡泡。圖片或精確座標缺少時顯示「尚未提供精確位置」，仍可開啟完整樓層圖。720 px 以下隱藏縮圖，只保留「樓層 · 在平面圖定位」主操作。

## 實際截圖

以下均由本機 Chrome + Playwright 對隔離 PostgreSQL fixture 實際產生；正式版使用官方 2F 資料。

- [正式資料平面圖模式](screenshots/ui/map-mode-official.png)
- [正式資料列表模式](screenshots/ui/list-mode-official.png)
- [241 官方圖局部位置預覽](screenshots/ui/official-location-241.png)
- [正式資料手機定位流程](screenshots/ui/mobile-locate-official.png)
- [測試模式 360°／管理流程使用的桌面局部預覽](screenshots/ui/location-preview.png)

六個樓層的圖面區域截圖仍見 [正式資料交付](OFFICIAL_DATA.md)。

## 自動化與瀏覽器結果

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests/space -p "test*.py" -v
# Ran 20 tests ... OK

.venv\Scripts\python.exe tests/space/serve_browser.py
uv run --no-project --with playwright python -u tests/space/browser_test.py
# 4 組 PASS：雙模式／局部預覽／深連結手機／管理流程

$env:SPACE_BROWSER_OFFICIAL='1'
.venv\Scripts\python.exe tests/space/serve_browser.py
uv run --no-project --with playwright python -u tests/space/browser_official.py
# B1～5F 與搜尋定位全部 PASS
```

局部預覽測試檢查圖片顯示寬度約為容器 2.8 倍，203 的標記中心落在預覽中央；模式測試檢查共享樓層與篩選、列表定位、主圖繼續點選 204、選取排除提示及 `#classroom-2`。手機測試檢查縮圖隱藏、定位按鈕可用且頁面無水平溢出。管理回歸涵蓋樓層／教室／座標／照片／全景、停用／啟用／安全刪除及 XSS 文字顯示。

## 本階段修改

- `www/space/index.html`：雙模式首頁、共用工具列、唯一詳細面板容器；保留完整管理表單。
- `www/space/space.css`：桌面雙欄、手機單欄、透明互動區、選取圓環、卡片與局部裁切樣式。
- `www/space/space.js`：共享狀態、模式切換、跨樓層搜尋、定位、局部裁切及原管理流程整合。
- `tests/space/browser_test.py`：雙模式、預覽幾何、手機、全景及管理回歸。
- `tests/space/browser_official.py`：六層官方對照、203／204／241 搜尋與正式版截圖。
- `docs/space/README.md`、`TEST_RESULTS.md`、本文件及 `screenshots/ui/`：現行操作與驗收證據。

尚未取得的真實 360° 素材仍顯示「尚未提供 360° 全景」；未新增或假造任何全景、平面圖、座標、容量、設備、照片或借用資格。
