# Space 驗證結果

> 正式資料來源見 [OFFICIAL_DATA.md](OFFICIAL_DATA.md)。現行列表與地圖導覽見 [MAP_NAVIGATION.md](MAP_NAVIGATION.md)。以下保留各階段的驗收結果。

## 2026-12-03 列表與平面圖導覽

- PostgreSQL、FastAPI 和幾何檢查共 21 項通過，含原本 20 項與新增的六層座標範圍及無重疊檢查。
- 官方 Chrome 回歸比對六層圖面網址、尺寸、編號、名稱及用途。驗證 1440px 和 390px 的 SVG 對齊、203／204 相鄰區域及間隙、241 點擊後切換列表、過濾條件調整、同層改選與跨層定位。桌面回到 2F 150% 時，捲動值仍為 X=55、Y=336 CSS px，且同樓層資料未再次請求。
- 390px Chrome 觸控模擬驗證拖曳、點選、200% 返回、瀏覽器視覺縮放 125% 後的點選。瀏覽器上一頁／下一頁、深層連結與手機隱藏局部縮圖亦通過。
- 示範模式 Chrome 驗證 360° 拖曳、角色權限、管理員樓層／教室／素材操作、座標儲存後重新載入及換層、停用／啟用與安全刪除。測試使用可回滾 schema。此次驗收使用 Chrome，未在實體手機和 Safari 執行。

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests/space -v
uv run --no-project --with playwright python -u tests/space/browser_test.py
uv run --no-project --with playwright python -u tests/space/browser_official.py
```

兩套瀏覽器測試各自啟動 `tests/space/serve_browser.py`。後者的伺服器需使用 `SPACE_BROWSER_OFFICIAL=1`，且執行時需連得上官方網站。

## 2026-12-02 UI/UX 重構回歸

- 真實 PostgreSQL 隔離 schema：最終執行 `Ran 20 tests in 2.007s`，`OK`，0 失敗、0 跳過。包含原 19 項與正式資料升級測試；未重設 public schema。
- `browser_test.py`：平面圖預設模式、列表切換、共用篩選、唯一詳細面板、局部裁切幾何、定位、深連結、390 px 手機、360° 拖曳及管理員 CRUD 全部通過，無未捕捉 JavaScript 錯誤。
- `browser_official.py`：B1、1F、2F、3F、4F、5F 逐層比對官方頁面 URL、清單、圖片原始尺寸及所有 123 個已確認百分比座標；桌面與 390 px 均通過。203、204、241、441、B03 搜尋與自動樓層定位通過。
- 原 14 組核心 Space API 與第二階段 2 個正式目錄端點均未變更路徑或回傳契約；後端整合測試覆蓋公開查詢與全部管理寫入。
- 語法／靜態檢查：`node --check www/space/space.js`、Python `compileall`、`git diff --check` 通過。

驗證日期：2026-12-02（Asia/Taipei）。環境：Windows、專案 Python 3.12 虛擬環境、PostgreSQL 17.10、本機 Chrome headless + Playwright。WebGL 測試使用 SwiftShader 軟體渲染。

## 後端與資料庫：19 項通過，0 失敗、0 跳過

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests/space -v
```

最後執行：`Ran 19 tests in 1.807s`，`OK`。其中 17 項是真實 PostgreSQL／FastAPI 整合測試，2 項為模型驗證測試。

測試連到本機設定中的資料庫，但建立隨機 `space_test_<uuid>` schema 並限制 search_path，Core 只在測試 schema 產生隔離 fixture。每項測試使用 savepoint 回滾，結束整體 ROLLBACK，連 schema 一併撤銷。沒有 DROP SCHEMA、資料庫重設、public 表結構修改或真實帳號變動。

最初在受限沙箱內無法連線 PostgreSQL，只跑到 2 項模型測試、整合測試跳過；解除本機連線限制後已實際重跑，以上 19 項通過是後續真實執行結果。若其他環境沒有可用 PostgreSQL，套件會明確報 SkipTest，不代表整合驗證通過。可用 `SPACE_TEST_DATABASE_URL` 指定另一個有 CREATE SCHEMA 權限的測試資料庫；不在文件或輸出中放帳密。

| 驗收要求 | 已執行的證據 |
|---|---|
| 1. 訪客查詢 | GET 列表／教室詳細 200；瀏覽器免登入搜尋 |
| 2. 訪客平面圖與 360° | 公開樓層／媒體 API 200；本地圖片 200；Chrome 實際 WebGL 載入 |
| 3. 學生／教師不能新增 | 兩角色對全部 9 類管理端點皆 403；訪客皆 401 |
| 4. 管理員新增 | POST 201，直接 SQL 查到同一筆共用 spaces |
| 5. 管理員修改 | PUT 200，共用 code/name/capacity 更新，ID 不變 |
| 6. 無引用安全刪除 | DELETE 200，後續 GET 404，擴充資料連動移除 |
| 7. 引用不可破壞性刪除 | 實際 FK fixture：RESTRICT、CASCADE、SET NULL 皆回 409；非 id 外鍵參照也受保護 |
| 8. 編號唯一 | 重複新增 409；媒體重複也回 409 |
| 9. 容量 > 0 | 0、負數、不合法型別拒絕；模型與 API 皆驗證 |
| 10. 共用 spaces 同步 | 新增後直接 PostgreSQL SELECT 驗證 |
| 11. 共用欄位一致性 | 修改驗證；錯誤樓層 FK 時，新增／修改都完整回滾 |
| 12. 地圖教室 ID 對應 | API markers 的 id／座標驗證；瀏覽器點圖定位與公開標記跳轉 |
| 13. 全景實際載入 | PNG 200、Pannellum isLoaded、拖曳 yaw 改變、縮放 hfov 改變；切換教室與第二張全景 |
| 14. 無素材／錯誤提示 | 無照片／全景／平面圖提示；圖片 404 的可讀失敗狀態 |
| 15. 停用保留歷史 | FK fixture 原列保留；列表與地圖排除停用；詳細查詢保留；重新啟用 |
| 16. 共用帳號流程 | 真正的 main.py 掛載及 Session；註冊→pending 拒登→管理員清單與核准→登入／me→登出 |
| 17. 不影響其他模組檔案 | Git 路徑限制檢查；禁止修改路徑無 diff |

另驗證：冪等初始化保留人工編輯與已移除媒體、非法 URL／座標、教室不存在、錯誤查詢參數、媒體與教室的所有權關聯、過期管理員角色、跨站 Origin、連線錯誤不洩漏例外內容。

## 瀏覽器驗證：通過

兩個 PowerShell 視窗，皆在專案根目錄：

```powershell
# 視窗一：隔離測試伺服器；結束 Ctrl+C，測試資料整體回滾
.venv\Scripts\python.exe tests/space/serve_browser.py

# 視窗二：Playwright 安裝在 uv 暫存環境，不修改專案依賴
uv run --no-project --with playwright python -u tests/space/browser_test.py
```

腳本先確認 `/__space_test_fixture` 是專屬隔離測試伺服器，才建立資料。該識別端點只存在測試程式，正式 main.py 不會加入。執行前應重新啟動隔離伺服器，避免前次未停止的測試 fixture 影響樓層順序。

實際完成：

- 訪客搜尋、重設、開啟教室詳細，管理入口隱藏。
- 本地全景載入、真實滑鼠拖曳、縮放按鈕、教室切換、不同全景切換。
- 樓層標記點擊；390px 手機寬度無橫向溢出，標記中心仍位於圖片 25% 位置。
- 學生及教師看不到管理介面。
- 管理員透過表單新增樓層／教室、點圖設座標、修改容量、新增兩筆全景及照片資源。
- 含 HTML／onerror 的教室名稱以純文字顯示，沒有執行腳本。
- 缺少平面圖／全景／照片及錯誤照片路徑都有提示。
- 停用→借用連結隱藏→啟用→借用連結恢復→刪除→API 404。
- 手機管理版面無橫向溢出，無未捕捉 JavaScript 例外。

截圖已實際檢視：[公開頁](screenshots/public.png)、[手機頁](screenshots/mobile.png)、[管理頁](screenshots/admin.png)。管理截圖中故意的失效照片是測試錯誤處理，並非交付素材遺漏。

## 靜態與 Git 檢查

```powershell
node --check www/space/space.js
.venv\Scripts\python.exe -m compileall -q modules/space tests/space
git diff --check
git branch --show-current
git status --short --untracked-files=all
git diff --stat
```

語法與 whitespace 檢查通過；分支維持 `feature/space`。開始時工作區乾淨，因此所有列出的變更都屬本次 Space 實作。完整檔案清單見交付 README。

`git diff --stat`（只計已追蹤的 3 個修改檔案，不包含新檔）：

```text
 modules/space/db.py     |  98 ++++++++++++-----
 modules/space/router.py | 281 +++++++++++++++++++++++++++++++++++++++++++++---
 www/space/index.html    |  99 +++++++++++++++--
 3 files changed, 429 insertions(+), 49 deletions(-)
```

新增的 Python、JS、CSS、素材、vendor、測試、文件與截圖仍為 untracked；沒有暫存、Commit 或 Push。

最終 `git status --short --untracked-files=all`：

```text
 M modules/space/db.py
 M modules/space/router.py
 M www/space/index.html
?? docs/space/README.md
?? docs/space/TEST_RESULTS.md
?? docs/space/screenshots/admin.png
?? docs/space/screenshots/mobile.png
?? docs/space/screenshots/public.png
?? modules/space/models.py
?? tests/space/browser_test.py
?? tests/space/generate_demo.py
?? tests/space/serve_browser.py
?? tests/space/test_space.py
?? www/space/assets/demo-panorama.png
?? www/space/assets/demo-plan.svg
?? www/space/space.css
?? www/space/space.js
?? www/space/vendor/LICENSE
?? www/space/vendor/pannellum.css
?? www/space/vendor/pannellum.js
```

最終路徑自動檢查：3 個已追蹤檔案修改、17 個新檔，全部在允許範圍。測試伺服器已停止；唯讀確認原本 public.spaces 的 4 筆教室與名稱仍保留、殘留測試 schema 為 0。public 中尚未建立 Space 擴充表（測試未套用到正式資料）；下次依原方式啟動 main.py 時會自動進行已驗證的新增表初始化。

## 尚待實際環境驗收

- 真實管院照片、全景、樓層平面圖、容量與設備尚待權責單位確認及提供授權；目前標示示範，沒有宣稱為真實配置。
- Booking／Course 目前仍是公版空殼；已以真實 PostgreSQL FK fixture 驗證刪除保護，但尚不能宣稱完整借用／排課流程整合通過。
- 跨模組交易中檢查啟用狀態及並行核准／排課，需對方實作後共同驗收。
- 本次驗證 Chrome headless 軟體 WebGL；實際手機硬體、Safari、外站圖片 CORS 及大型真實全景仍需部署後測試。
- Core 既有安全技術債及預設教室種子重插入行為未修改，詳見交付 README 的協調事項。
