# 暨大管院 Space 正式資料交付

以管理學院 2026-11-24 更新的頁面為準。正式模式使用官方原圖、官方網頁清單的編號、名稱及用途標籤。所有圖面使用完整 PNG，保持原方向、尺寸比例、圖例與配置。來源網站未找到原圖的再散布授權，所以系統引用官方圖片原網址。下表截圖供本次核對，系統執行時不使用截圖。若官方主機無法連線，頁面提供原始來源連結與載入失敗提示。

| 樓層 | 清單項目 | 位置標記 | 官方對照 | 本機系統畫面 |
|---|---:|---:|---|---|
| B1 | 13 | 13 | [官方清單與圖面](https://cm.ncnu.edu.tw/p/406-1066-39100,r1554.php?Lang=zh-tw#floor-B1) · [原 PNG](https://cm.ncnu.edu.tw/var/file/66/1066/img/10/542966494.png) | [B1 截圖](screenshots/official/B1.png) |
| 1F | 19 | 19 | [官方清單與圖面](https://cm.ncnu.edu.tw/p/406-1066-39100,r1554.php?Lang=zh-tw#floor-1F) · [原 PNG](https://cm.ncnu.edu.tw/var/file/66/1066/img/10/726046947.png) | [1F 截圖](screenshots/official/1F.png) |
| 2F | 26 | 26 | [官方清單與圖面](https://cm.ncnu.edu.tw/p/406-1066-39100,r1554.php?Lang=zh-tw#floor-2F) · [原 PNG](https://cm.ncnu.edu.tw/var/file/66/1066/img/10/777272264.png) | [2F 截圖](screenshots/official/2F.png) |
| 3F | 30 | 30 | [官方清單與圖面](https://cm.ncnu.edu.tw/p/406-1066-39100,r1554.php?Lang=zh-tw#floor-3F) · [原 PNG](https://cm.ncnu.edu.tw/var/file/66/1066/img/10/510566206.png) | [3F 截圖](screenshots/official/3F.png) |
| 4F | 30 | 30 | [官方清單與圖面](https://cm.ncnu.edu.tw/p/406-1066-39100,r1554.php?Lang=zh-tw#floor-4F) · [原 PNG](https://cm.ncnu.edu.tw/var/file/66/1066/img/10/701063044.png) | [4F 截圖](screenshots/official/4F.png) |
| 5F | 5＋1 群組 | 5 | [官方清單與圖面](https://cm.ncnu.edu.tw/p/406-1066-39100,r1554.php?Lang=zh-tw#floor-5F) · [原 PNG](https://cm.ncnu.edu.tw/var/file/66/1066/img/10/347424809.png) | [5F 截圖](screenshots/official/5F.png) |

瀏覽器從官方網頁擷取 123 筆清單列，逐一比對各列編號、名稱與用途標籤，也比對六個瀏覽器圖面網址、原圖 SHA-256 和尺寸。123 個定位點取自對應官方房間方塊。圖面放大及切換桌面／手機版時，定位座標仍依原圖百分比計算。

官方總數 198 以 123 個清單項目和 75 間 5F 教師研究室表達。系統呈現 124 筆查詢項目，其中一筆是群組。5F 原圖仍可查看已印出的房號，清單不展開號段，也不替群組指定單一房間位置。1F、3F、4F 的合併編號保留官方寫法。

## 來源與缺項

- 完整逐筆來源、六張原圖 SHA-256、用途與定位點都在 [official_catalog.json](../../modules/space/official_catalog.json)。每筆補充資料保留提供者頁面、原標題、照片 URL，以及已擷取的容量及設備。補充資料來源為 [管理學院教室空間](https://cm.ncnu.edu.tw/p/403-1066-1366-1.php?Lang=zh-tw)、[國企系第 1 頁](https://www.ibs.ncnu.edu.tw/index.php/resources/space-classroom)、[第 2 頁](https://www.ibs.ncnu.edu.tw/index.php/resources/space-classroom?start=16)、[第 3 頁](https://www.ibs.ncnu.edu.tw/index.php/resources/space-classroom?start=32)。
- 33 筆有採用的官方容量，90 筆個別空間容量待確認。35 筆有可用的文字設備資訊，其餘顯示尚未提供。實際請求 104 個來源照片網址，101 個回傳圖片，210、312、443 各有一個網址回傳 404，已移出相簿並保留於來源索引。30 筆個別空間有可載入的普通照片，其餘 93 筆尚未提供。
- 主來源決定名稱和用途。例如 B11 採袁頌西講堂、260／268 採會議室、371 採會議廳、427 採一般教室、432 採國企系研討室、350 採國企系研討及授課教室。其他頁面發生名稱、用詞與分類差異時，補充來源仍列出原標題。305 和 328 的其他來源用法與主清單相反，先不採用該來源的容量及設備，普通照片仍可透過對應房號的官方來源核對。
- [官方借用指南](https://cm.ncnu.edu.tw/p/406-1066-37926,r1554.php?Lang=zh-tw) 要求查詢場地、提出申請並取得核准。公開容量、照片或用途分類未被當成系統內的開放核准。初始 0 筆開放，管理員可填核准依據後啟用借用。
- 正式匯入的 123 筆個別項目皆尚未提供 360° 全景。逐筆清單見下方，管理員可沿用原媒體維護功能，新增真正的全景素材。

## 公版資料遷移及 Booking／Course

| 公版編號 | 正式樓層及名稱 | 容量 |
|---|---|---|
| 203 | 2F 一般教室（資管系） | 官方 40 |
| 204 | 2F 一般教室（資管系） | 官方 40 |
| 441 | 4F 研討室（資管系） | 待確認。Space 回傳 null，共用原值僅因既有非空限制保留 |
| 443 | 4F 一般教室 | 官方 50。若已有外部參照，差異寫入匯入報告並保留既有共用值 |

以 `spaces.code` 比對，四個公版 ID 都保留。正式查詢已切換掉舊的示範樓層、位置及媒體。原有示範資料可留在資料庫，正式 API 隱藏標為示範的樓層和媒體。示範素材只在獨立測試 schema 的 `SPACE_TEST_MODE=1` 使用。正式安裝應使用預設設定。

本機 `ibs_system` 實際匯入結果為 30 筆新增共用空間、4 筆既有空間（203＝1、204＝2、441＝3、443＝4）、89 筆僅在目錄的個別空間，加上 5F 群組。原共用表由 4 筆增為 34 筆，帳號筆數和既有 ID 核對一致。此本機匯入未發現須保留的參照差異。另以隔離外鍵測試驗證發生差異時的保留行為。

`space_catalog` 保存官方清單與未能連結共用 ID 的項目，`space_catalog_imports` 記錄版本與差異。這兩張表僅供 Space 查詢及稽核，外部模組仍只使用 `spaces.id`。共用表的容量必填且大於零，新項目只有在容量確認後才建立共用列。管理員能在目錄詳情補登容量或維護說明、設備及定位；正式資料更新與匯入各自在交易內執行。匯入只做一次，同一版本重啟不覆蓋日後管理員維護。

`space_details` 新增用途、核准狀態、核准依據與容量可信狀態。原路由保留。公開介面呼叫 `GET /api/space/classrooms?include_directory=true` 顯示全部清單，可加 `space_type` 或原本的樓層／容量條件。容量篩選排除未知。目錄項目以 `GET /api/space/directory/{code}` 取得，回傳的 `id` 可為 null。管理員用相同表單欄位執行 `PATCH /api/space/directory/{code}` 維護尚無 ID 的空間，或使用原 POST 在確認容量後建立共用 ID。

Booking／Course 新選單須用 `GET /api/space/classrooms?bookable_only=true`，只接收啟用且核准的 `id`。既有紀錄仍使用原 ID 查詢。不可只用 `SELECT * FROM spaces` 作為可借用清單。提交或核准時在自己的交易鎖定共用空間列，重新確認 Space 設定及時段衝突。此交付沒有修改 Booking、Course、Core 的程式。

## 驗證

- `.venv\Scripts\python.exe -m unittest discover -s tests/space -v`：原 19 項加正式資料升級測試，20 項通過。升級測試涵蓋已引用的 443、ID、原帳號流程、兩次匯入、示範隔離、目錄補登與預約白名單。
- 以 `SPACE_BROWSER_OFFICIAL=1` 啟動 `tests/space/serve_browser.py`，執行 `uv run --no-project --with playwright python -u tests/space/browser_official.py`。Chrome 六層比對、桌面及 390 px 手機縮放、編號搜尋與樓層定位通過。
- 使用獨立測試 schema 重跑 `tests/space/browser_test.py`，訪客搜尋、360° 渲染與拖曳縮放、手機圖面、管理員操作、缺少資源提示、停用與重新啟用均通過。瀏覽器測試伺服器已停止。
- 執行 `node --check www/space/space.js` 與 `git diff --check`。

## 全景尚未提供清單

以下列出全部 123 筆個別清單項目。5F 的教師研究室另外保留群組，不列為個別空間。

| 樓層 | 編號 |
|---|---|
| B1 | B03、B04、B05、B07、B08、B09、B11、B12、B13、B15、B24、B25、B28 |
| 1F | 103、104、106、107、109、110-1、110-2、111、112、113、115、116、117、125-1、125-2、126-1・126-2、127、135、136 |
| 2F | 203、204、206、207、210、211、212、213、215、217、225、226、228、229、237、239、241、249、251、253、255、260、266、268、269、270 |
| 3F | 303、304、305、307、308、309、312、313、314、315、316、318、319、320、328、329、331、332、338、339、341、342、350、351、352、354、358、359、360・361、371 |
| 4F | 404、405、406、409-1・409-2、410-1・410-2、411-1・411-2、412-1・412-2、413-1・413-2、414-1・414-2、417、418、419、427、428、429、431、432、438、439、441、442、443、451、452、453、455、456、457、461、462 |
| 5F | 5022、5032、5046、5085、5086 |

## 第二階段完成時的 Git 工作區清單

分支 `feature/space`。以下是正式資料第二階段完成時的快照；後續 UI/UX 重構新增內容見 [UI_UX.md](UI_UX.md)。所有路徑均在允許範圍，未執行 Commit、Push、Merge 或切換分支。

```text
 M modules/space/db.py
 M modules/space/router.py
 M www/space/index.html
?? docs/space/OFFICIAL_DATA.md
?? docs/space/README.md
?? docs/space/TEST_RESULTS.md
?? docs/space/screenshots/admin.png
?? docs/space/screenshots/mobile.png
?? docs/space/screenshots/official/1F.png
?? docs/space/screenshots/official/2F.png
?? docs/space/screenshots/official/3F.png
?? docs/space/screenshots/official/4F.png
?? docs/space/screenshots/official/5F.png
?? docs/space/screenshots/official/B1.png
?? docs/space/screenshots/public.png
?? modules/space/models.py
?? modules/space/official.py
?? modules/space/official_catalog.json
?? tests/space/browser_official.py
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

`git diff --stat` 只涵蓋已追蹤檔案。

```text
 modules/space/db.py     | 109 ++++++++++---
 modules/space/router.py | 396 ++++++++++++++++++++++++++++++++++++++++++++++--
 www/space/index.html    | 103 +++++++++++--
 3 files changed, 559 insertions(+), 49 deletions(-)
```
