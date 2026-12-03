# Space 模組交付與整合契約

> 正式資料與來源見 [OFFICIAL_DATA.md](OFFICIAL_DATA.md)。現行列表、位置預覽與平面圖返回操作見 [MAP_NAVIGATION.md](MAP_NAVIGATION.md)。以下保留第一階段的資料契約與交付紀錄。

開發分支：`feature/space`。本次僅修改 `modules/space/`、`www/space/`，新增 `tests/space/`、`docs/space/`。沒有修改共用 Core、入口、依賴清單、Booking、Course 或根目錄 README。沒有 Commit、Push、切換分支或建立 PR。

## 完成功能與啟動

- 訪客免登入：教室列表、編號／名稱搜尋、樓層與容量篩選、詳細資訊、照片與來源。
- 本地 Pannellum 2.5.7：360° 拖曳、縮放、全螢幕、切換教室及多個全景；無素材與載入失敗提示。
- 樓層選擇、平面圖、可點擊教室標記及詳細頁定位；百分比座標適應螢幕尺寸。
- 管理員：新增／完整修改／安全刪除／停用／重新啟用教室，維護設備、來源、照片／全景、樓層與標記。
- 交易一致性、重複編號衝突、輸入驗證、後端管理權限、最新帳號角色／狀態確認、跨站管理請求拒絕。
- 使用共用 `api()`、`renderNavbar()`、`showMessage()` 與 CSS，原生 JavaScript；使用文字 DOM API 防止輸入變成 HTML。

從專案根目錄依原本方式啟動：

```powershell
uv run fastapi dev main.py
```

開啟 `http://127.0.0.1:8000/space/`。`main.py` 原有初始化順序會呼叫 Space 的 `create_tables()` 與 `insert_test_data()`，不需修改入口或重設資料庫。新增表以同一交易建立，`IF NOT EXISTS`／唯一性約束確保重複啟動安全。

## 檔案清單

| 路徑 | 用途 |
|---|---|
| `modules/space/db.py` | 新增擴充表、索引與可重複執行的示範資料初始化 |
| `modules/space/router.py` | 公開查詢、管理 CRUD、交易與外鍵保護 |
| `modules/space/models.py` | FormData 欄位、網址與座標驗證 |
| `www/space/index.html` | 公開查詢、詳細區塊、地圖、管理表單 |
| `www/space/space.js` | API 串接、Pannellum、地圖、管理與狀態處理 |
| `www/space/space.css` | 延續公版配色的響應式版面 |
| `www/space/assets/demo-plan.svg` | 自製示意平面圖，非真實建築 |
| `www/space/assets/demo-panorama.png` | 自製 2048×1024 全景測試網格，非教室照片 |
| `www/space/vendor/pannellum.js`、`pannellum.css`、`LICENSE` | 固定版本本地播放器及 MIT 授權 |
| `tests/space/test_space.py` | 標準函式庫 unittest、真實 PostgreSQL 整合驗證 |
| `tests/space/generate_demo.py` | 可重製原創全景測試網格，不需要影像依賴 |
| `tests/space/serve_browser.py` | 隔離、可回滾的瀏覽器測試伺服器 |
| `tests/space/browser_test.py` | Playwright 前端流程、WebGL、手機版面測試 |
| `docs/space/README.md`、`TEST_RESULTS.md` | 操作與契約、驗證結果 |
| `docs/space/screenshots/` | 實際瀏覽器驗收截圖 |

## 資料表

共用 `spaces(id, code, name, capacity)` 的定義完全不變；只透過 Space 管理 API 新增／更新列。ID 由原有 identity 產生，不重新編號。教室新增與擴充資料寫入同一交易，任一步失敗全部回滾。

| 表 | 欄位與規則 |
|---|---|
| `space_floors` | `id` identity PK；`name` 唯一樓層名稱；`sort_order` 整數排序；`plan_url` 圖片路徑；`source` 來源／授權；`is_demo` 是否示意圖 |
| `space_details` | `space_id` PK/FK → `spaces.id`，ON DELETE CASCADE；`floor_id` 可空 FK → `space_floors.id`，ON DELETE RESTRICT；`description`、`equipment`、`source` 文字；`is_demo`、`is_active` 布林；`marker_x`、`marker_y` 可空 DOUBLE PRECISION |
| `space_images` | `id` identity PK；`space_id` FK → `spaces.id`，ON DELETE CASCADE；`kind` 限 `photo`／`panorama`；`url`、`caption`、`source`；`is_demo`；唯一 `(space_id, kind, url)` |

`marker_x`、`marker_y` 必須同時為空，或同時為 0–100 且指定樓層。原點在圖片左上角；X 往右、Y 往下。`space_details.floor_id` 有索引；圖片唯一索引以 `space_id` 開頭，支援教室媒體查詢。未建立擴充列的舊教室以 LEFT JOIN 讀取，`is_active` 預設為 true，樓層／媒體顯示尚未提供。

初始化僅對仍符合公版原始編號、名稱及容量的四間測試教室新增示範擴充資料，不新增共用教室、不覆蓋原值。已有擴充列不會被覆寫；刪除媒體後不會在重啟時重新加入。種子樓層稱「示意 2F」「示意 4F」，不是查證過的實際樓層資訊。

刪除先鎖定 `spaces` 列，從 PostgreSQL catalog 找出所有外鍵參照（不依賴 Booking／Course 的表名），檢查引用資料。即使對方外鍵設定 CASCADE 或 SET NULL，仍拒絕刪除並回傳 409。僅自有擴充表可隨教室刪除；絕不刪除其他模組資料。其他模組必須確實建立外鍵；無外鍵的非正式引用無法自動識別。

## API 路徑與回傳

前綴皆為 `/api/space`。讀取免登入；管理端點沿用共用 Session Cookie，需啟用中的 admin。

成功統一 `{"data": ...}`；新增 201，讀取／修改／刪除 200；錯誤 `{"detail":"可顯示的訊息"}`。400 參數錯誤、401 未登入、403 權限不足／跨站、404 資源不存在、409 唯一性／引用衝突、503 資料庫暫時失敗。錯誤不含 SQL、連線字串或密碼。

| Method | 路徑 | 說明／參數 |
|---|---|---|
| GET | `/classrooms` | 教室列表；`q` 編號／名稱不分大小寫的字面搜尋，`floor_id`，`min_capacity`，`max_capacity`，`active_only` 預設 true |
| GET | `/classrooms/{space_id}` | 教室詳細資料、`images` 與 `floor_plan`，停用教室仍可查閱 |
| GET | `/classrooms/{space_id}/images` | 此教室所有照片／全景 |
| GET | `/floors` | 依排序／名稱排列的樓層清單 |
| GET | `/floors/{floor_id}` | 平面圖與 `markers`（僅啟用且已定位教室） |
| POST | `/classrooms` | 管理員新增教室，傳 Classroom 表單 |
| PUT | `/classrooms/{space_id}` | 管理員完整取代教室基本及擴充欄位，媒體不變 |
| PATCH | `/classrooms/{space_id}/active` | 只傳 `is_active=true/false`；保留其他欄位與歷史 |
| DELETE | `/classrooms/{space_id}` | 無外部引用才刪除；成功 `data={id,deleted:true}` |
| POST | `/floors` | 新增樓層，傳 Floor 表單 |
| PUT | `/floors/{floor_id}` | 完整修改樓層，傳 Floor 表單 |
| POST | `/classrooms/{space_id}/images` | 新增媒體，傳 Media 表單 |
| PUT | `/classrooms/{space_id}/images/{image_id}` | 修改此教室的指定媒體，傳 Media 表單 |
| DELETE | `/classrooms/{space_id}/images/{image_id}` | 移除指定媒體連結，不刪除圖片檔案 |

所有管理寫入使用 **FormData 或 application/x-www-form-urlencoded，不是 JSON body**，相容公版 `api(url, {method, data})`。PUT 是完整取代；省略選填欄位會套用預設值，僅停用／啟用請使用 PATCH。空 `floor_id/marker_x/marker_y` 代表 null。

| 表單 | 欄位 |
|---|---|
| Classroom | 必填 `code`（1–50）、`name`（1–200）、`capacity`（整數 1–100000）；選填 `floor_id`、`description`（10000 字）、`equipment`（5000 字）、`source`（2000 字）、`is_demo`（預設 false）、`is_active`（預設 true）、`marker_x`、`marker_y` |
| Floor | 必填 `name`（1–80）；選填 `sort_order`（-1000–1000，預設 0）、`plan_url`、`source`（各 2000 字）、`is_demo`（預設 false） |
| Media | 必填 `kind=photo/panorama`、`url`（1–2000）；選填 `caption`（500 字）、`source`（2000 字）、`is_demo`（預設 false） |

資源 URL 僅允許 HTTPS 或 `/space/assets/` 底下的站內路徑，不接受 javascript、data、協定相對 URL、帳密與目錄穿越。這是資源位置維護，不是檔案上傳服務；先把已授權圖片放入該目錄或可用的 HTTPS 圖片主機。所有字串輸入前後空白會移除，未定義欄位會拒絕。

教室列表欄位：`id, code, name, capacity, floor_id, floor, description, equipment, source, is_demo, is_active, marker_x, marker_y, photo_url, photo_is_demo`。詳細查詢另有 `images` 陣列及 `floor_plan`（Floor 物件或 null）。圖片物件欄位與 `space_images` 相同。樓層詳細的 `markers` 是相同教室列表物件，`id` 就是共用 `spaces.id`。

範例（已登入管理員，在使用公版 common.js 的頁面）：

```javascript
const {data: rooms} = await api('/api/space/classrooms?min_capacity=30');
const {data: room} = await api('/api/space/classrooms', {
  method: 'POST',
  data: {code: 'DEMO-01', name: '示範教室', capacity: 30, is_demo: true}
});
await api(`/api/space/classrooms/${room.id}/active`, {
  method: 'PATCH', data: {is_active: false}
});
```

## 前端操作

1. 訪客開啟 `/space/` 預設進入列表模式，兩種模式共用搜尋、樓層、用途及容量條件。
2. 平面圖可放大、縮小、拖曳及恢復比例。點擊官方圖上的房間區域會展開同一間教室的卡片與詳細資訊。詳細資訊的「← 返回平面圖」會恢復剛才的樓層、縮放與捲動位置。
3. 列表卡片顯示編號、名稱、樓層、用途、容量及官方照片；無照片統一顯示「尚未提供照片」。
4. 詳細面板在桌面顯示官方圖的局部裁切位置預覽，手機在面板頂部提供定位操作。「在平面圖定位」會主動將目標教室移入視野。
5. 詳細面板保留設備、照片、Pannellum 全景、借用狀態、官方來源及管理員操作。深連結仍為 `/space/#classroom-<id>`；未連結共用 ID 的正式目錄項目使用 `#directory-<code>`。
6. 管理員透過原登入頁登入後，才顯示編輯、停用、安全刪除、素材、樓層及座標維護；公開瀏覽與座標編輯模式分開。
7. 啟用且經核准可借用的教室才顯示「前往借用」→ `/booking/?space_id=<id>`；Space 不實作借用流程。

## 真實素材與可確認來源

2026-12-02 查閱 [國企系官方教室空間頁](https://www.ibs.ncnu.edu.tw/index.php/resources/space-classroom)。該頁的部分容量與公版測試值不同（例如 443），所以本次沒有把測試資料自動改為正式清冊，也沒有根據編號推定實際樓層、設備或位置。專案沒有額外老師簡報附件；依最新根 README 的老師要求及本次任務驗收清單實作。

仍需補充：經管院確認的正式教室清冊與容量、設備、照片使用授權、真正的 2:1 全景、每樓層正式平面圖及核實座標。

替換步驟：將圖片放入 `www/space/assets/` → 管理員更新樓層平面圖與 source → 更新教室實際基本資訊及位置 → 新增或修改照片／全景路徑 → 填來源／授權並在確認後取消「示範」 → 移除原示範素材連結。ID 不變，無需改 JavaScript 或資料庫結構。

Pannellum 使用固定 2.5.7 本地副本，來源為官方[下載說明](https://pannellum.org/download/)指向的 npm 發佈；授權見 `www/space/vendor/LICENSE`。全景格式依[官方文件](https://pannellum.org/documentation/overview/)，建議 2:1 等距柱狀投影、寬度 4096 px 以下。外站全景需正確 CORS；瀏覽器需支援 WebGL。示意 SVG 與測試 PNG 均為本專案原創，可自由使用，不冒充真實影像。

## Booking／Course 必要整合事項

- 新申請的選單使用 `GET /api/space/classrooms`（預設僅啟用）；顯示名稱用 `name/code`，儲存 `id` 作 `space_id` 外鍵。
- 查閱歷史使用 `GET /api/space/classrooms/{id}`，即使停用仍有資料。需要完整清單可傳 `active_only=false`。
- 共用主表沒有新增 `is_active` 欄位！直接 SQL 的模組請 LEFT JOIN `space_details d ON d.space_id=s.id`，以 `COALESCE(d.is_active, TRUE)` 判斷啟用。
- Booking 核准／Course 正式排課前，必須在自己的交易中鎖定 `spaces` 列並重新檢查啟用狀態；僅在前端讀一次清單不足以防止管理員同時停用。
- 教室停用不會自動取消既有借用或課程；本次不修改對方資料或業務狀態。
- `/booking/?space_id=<id>` 是本次預留的導向契約；Booking 目前是空殼，需由負責人實作讀取參數及借用表單。
- 所有教室引用都需真實 PostgreSQL FK，Space 才能保障刪除時辨識引用。測試使用隔離的 FK fixture；兩模組完整業務流程尚待整合驗收。

## Core 待協調（未修改）

- Core 每次啟動會插入四個預設教室編號；如果管理員刪除或改掉原始測試編號，Core 下次啟動可能重新插入該編號的新列。建議正式部署前由 Core 負責人將測試種子改為一次性／開發模式；現階段對公版四間教室優先停用，不刪除或更改編號。
- Core 密碼明文、預設 Session 金鑰、共用路由 CSRF、連線失敗訊息等既有技術債保持原樣。Space 自己的管理端點已重新檢查 DB 權限及 Origin，但不代表其他模組的同類問題已解決。
- Space 不修改 Core migration 邏輯；本次擴充表契約供組員確認後整合。未變動 `spaces` 原欄位定義。

驗證命令與真實執行結果見 [TEST_RESULTS.md](TEST_RESULTS.md)。
