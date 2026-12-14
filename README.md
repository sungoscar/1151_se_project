# 管院空間管理系統

> 115 學年度第 1 學期軟體工程學期專案｜**三模組整合版說明與開發規格 v3.2**  
> 適用分支：`合併版`（已整合 `feature/space`、`feature/booking`、`feature/course` 與全站統一視覺樣式）  
> **文件性質：本 README 說明系統架構、啟動方式、測試帳號與三模組實際完成之整合規格。**

## 0. 組員先讀：決策摘要與目前狀態

本專案由三人分別負責 **Space（管院空間查詢）**、**Booking（空間／物品預約借用）**、**Course（志願排課）**，並使用同一套登入、資料庫、教室主表與前端公版。完整整合需讓借用及排課使用一致的教室占用資訊。

### 0.1 已確認的業務規則

1. **一般借用依申請時間先後審核**：Booking 不因申請人是學生、教師或教師代借而自動提高優先權；較早送出者優先受理，但仍須管理員核准才取得使用權。
2. **多人可以同時申請**相同教室、重疊時段，處於 `pending` 的借用不鎖住教室；但同一帳號不能對同一教室重複送出重疊時段的有效借用申請。
3. **一筆借用申請只對應一間教室**；使用者可另送其他教室的申請，不設固定申請間數上限。須填寫實際用途。
4. **學生可以協助教師提出需求**：會議、講座等非正式課程活動仍屬 Booking；正式授課、補課、整學期課程需求則進 Course，由教師或管理員確認，學生不因此取得教師角色權限。
5. **教師排課志願允許重疊**，交由管理員人工協調；志願尚未正式排定時，不占用教室。
6. **已核准的一般借用與已正式排定的課程都占用教室**；同一教室、重疊時段不得同時有兩個有效占用。已核准借用不得被後續課程或其他申請直接覆蓋。
7. **待審核借用遇到教師正式排課需求**：由管理員查看兩者申請時間、用途、實際課程需要並協調處理；不自動將學生退件，也不因教師身分一律優先。正式排課前必須先處理相關衝突申請，確保不與既有核准占用重疊。
8. **Course 需支援單次排課與整學期每週固定排課**；管理員可調整整學期固定時段，也可只調整某一週。單週調課需釋放原週次占用、建立新週次占用，不影響其他週。
9. **借用取消**：`pending` 可由申請者自行取消；`approved` 後須交由管理員處理；已借出需先完成實際歸還或異常處理。
10. **物品借用管理數量**：可一次借用多項物品，核准時檢查指定時間的剩餘庫存，不可超借；未核准申請不預先保留庫存。

> **先申請先審核 ≠ 先送出就占用。** 衝突排序與最後核准是兩件事。Booking 的一般申請依時間排序；Course 的正式排課由管理員負責協調，不可擅自取消已核准借用。

### 0.2 目前程式狀態（以 `合併版` 為準）

| 範圍 | 目前狀態 | 說明 |
|---|---|---|
| FastAPI `main.py`、三模組 Router 掛載 | **已完成** | 統一入口與共用 Session |
| PostgreSQL 連線、`users` 與共用 `spaces` | **已完成** | 共用資料庫；含官方 34 間管院教室資料 |
| 註冊、登入、登出、審核、退件與帳號管理 | **已完成** | 三模組共用帳號與權限；密碼雜湊／CSRF 等列為公開部署前技術債 |
| `www/common/common.css`、`common.js` 與全站介面 | **已完成** | 統一大學資管系學術深藍視覺風格、滿版與大字體排版 |
| Space（管院空間查詢） | **已完成** | 免登入查詢、官方樓層平面圖（支援縮放滑桿）、360° 全景、管理員 CRUD、導向 Booking |
| Booking（空間／物品預約借用） | **已完成** | 日／週雙視圖、長按拖移選時段、雙模式借用、資管系教室權限控管、領用歸還、物品庫存管理 |
| Course（課程志願排課） | **已完成** | 三頁籤介面、單次／每週排課、單週例外調課與停課、拖曳調課、衝突清單、學生代提需求 |
| Space ↔ Booking 與 Booking ↔ Course 雙向整合 | **已完成** | 同步停用教室、雙向導頁、雙向正式排課與借用占用衝突檢查 |

## 一、老師要求與三人模組分工

| 模組 | 程式目錄 | API 前綴 | 必做功能 |
|---|---|---|---|
| 共用 Core | `core/`、`www/common/` | `/api/auth` | 註冊、帳號審核、登入／登出、所有模組共用使用者 |
| Space | `modules/space/`、`www/space/` | `/api/space` | 管理員增刪修改教室、免登入瀏覽教室資訊、360° 全景照片、管院平面圖與位置 |
| Booking | `modules/booking/`、`www/booking/` | `/api/booking` | 教室每週借用狀況、申請空間與多項物品、管理員審核及意見、領用／歸還、借用紀錄 |
| Course | `modules/course/`、`www/course/` | `/api/course` | 教師新增／修改／刪除自己的課程志願、課程清單、管理員管理所有課程與指派教師、週日曆、衝突清單、拖曳調課 |

**完整整合目標：** Space 查到的教室可直接供 Booking 選用；Booking 的借用與 Course 的正式課程必須反映在同一個教室占用判斷中。每位組員需保留合理的 Git Commit 紀錄。

## 二、使用技術與專案結構（對齊 `first` 實際程式）

| 部分 | 技術 |
|---|---|
| Python／依賴 | Python 3.12、`uv`、`pyproject.toml`、`uv.lock` |
| 後端 | FastAPI，三個模組均使用 `APIRouter` |
| 資料庫 | PostgreSQL，`psycopg 3`；**不是 SQLite** |
| Session | Starlette `SessionMiddleware`（Cookie 簽章，不代表加密） |
| 前端 | HTML、CSS、JavaScript；共用 `common.js`、`common.css`，Fetch API；不使用前端框架 |

```text
ibs_system/
├── main.py                  # 已有：建立 App、初始化 DB、掛上 Router、提供 www
├── pyproject.toml           # 已有：依賴
├── uv.lock                  # 已有：鎖定依賴
├── .python-version          # 已有：3.12
├── .env.example             # 已有：連線設定範例
├── .gitignore               # 已有：排除 .env/.venv 等
├── README.md                # 本文件
├── core/
│   ├── config.py            # 已有：DATABASE_URL / SECRET_KEY / ALLOW_SELF_REGISTER
│   ├── database.py          # 已有：get_connection、users/spaces、預設資料
│   ├── auth.py              # 已有：登入與角色檢查
│   └── router.py            # 已有：/api/auth
├── modules/
│   ├── space/               # 空間查詢：db.py、models.py、official.py、official_catalog.json、router.py
│   ├── booking/             # 預約借用：db.py、service.py、router.py
│   └── course/              # 志願排課：db.py、router.py
├── tests/
│   ├── test_booking.py      # Booking 模組單元測試（13 項）
│   └── space/               # Space 模組測試
└── www/
    ├── index.html / index.css / index.js
    ├── common/              # 共用導覽列、樣式、login / register / admin_users
    ├── space/               # 空間查詢前端（floor-map.js、space.js、space.css、vendor/pannellum）
    ├── booking/             # 預約借用前端（index.html、tokens.css、base.css、booking.css、booking.js）
    └── course/              # 志願排課前端（index.html）
```

**規則：** 三個模組的 Router 已由 `main.py` 掛載；模組組員原則上只改自己的 `modules/<module>/`、`www/<module>/`，不要重新建立 `app`、Session、`users` 或 `spaces`。新增共用程式（例如 `core/availability.py`）屬於**後續待實作**，必須先由三人協調維護人員。

## 三、安裝、啟動與本機測試

### 3.1 建立資料庫

先安裝並啟動 PostgreSQL，透過 pgAdmin 或 psql 執行：

```sql
CREATE DATABASE ibs_system;
```

### 3.2 設定 `.env`

Windows PowerShell（位於有 `main.py` 的專案根目錄）：

```powershell
Copy-Item .env.example .env
notepad .env
```

將連線字串改成自己的本機帳密：

```dotenv
DATABASE_URL=postgresql://postgres:你的本機密碼@localhost:5432/ibs_system
```

每位組員各自設定自己的 `.env`，**絕不可將真實密碼提交至 Git**。密碼若含特殊字元，應依 PostgreSQL URI 規則編碼。`SECRET_KEY` 建議使用 `.env` 配置一組長且隨機的值；目前程式仍有預設固定金鑰，開放網路前必須移除預設值。

### 3.3 安裝與啟動

```powershell
uv sync
uv run fastapi dev main.py
```

若已將 FastAPI 等依賴安裝在其他 Python 環境，可改用 `fastapi dev main.py`；但組員協作以 `uv sync` 的鎖定依賴版本為標準。**啟動會先連線資料庫並初始化資料表，資料庫未就緒會無法啟動。**

| 網址 | 功能 |
|---|---|
| http://127.0.0.1:8000/ | 首頁 |
| http://127.0.0.1:8000/common/login.html | 登入 |
| http://127.0.0.1:8000/common/register.html | 註冊 |
| http://127.0.0.1:8000/common/admin_users.html | 管理員帳號管理 |
| http://127.0.0.1:8000/docs | FastAPI API 測試頁 |
| http://127.0.0.1:8000/space/ | Space 管院空間查詢（免登入瀏覽、平面圖與 360°） |
| http://127.0.0.1:8000/booking/ | Booking 空間／物品預約借用（需登入） |
| http://127.0.0.1:8000/course/ | Course 課程志願排課（需登入） |

#### 執行自動化單元測試

```powershell
uv run python -m unittest tests/test_booking.py -v
```

### 3.4 測試帳號（僅限本機開發）

目前初始化程式會建立以下測試帳號，密碼均為 `1234`：

| 帳號 | 身分 | 狀態 |
|---|---|---|
| `admin` | 管理員 | `active` |
| `teacher1` | 教師 | `active` |
| `student1`、`student2` | 學生 | `active` |
| `pending1` | 學生 | `pending` |
| `rejected1` | 教師 | `rejected` |

測試空間：203、204、441、443 教室。**以上帳密不得用於公開部署或真實資料。**

### 3.5 資料庫重設（危險操作）

既有指令：

```powershell
uv run python -m core.database reset
```

程式會要求輸入 `yes`，然後執行 `DROP SCHEMA public CASCADE`，**刪除全部模組的資料表及資料**。僅可在可丟棄的個人測試庫使用；**不可當作日常修改欄位的方法**，也不可對共用／正式資料庫執行。新增欄位採經組員審查的 SQL Migration（例如版本化 `ALTER TABLE`），並保留原有資料。

## 四、共用帳號與權限（目前已有程式）

### 4.1 使用者與操作權限

| 功能 | 訪客 | 學生 | 教師 | 管理員 |
|---|:---:|:---:|:---:|:---:|
| 瀏覽 Space 教室、平面圖、360° | ✓ | ✓ | ✓ | ✓ |
| 一般借用申請及自己的紀錄 | — | ✓ | ✓ | ✓ |
| 自行取消自己的 `pending` 借用 | — | ✓ | ✓ | ✓ |
| 提交代教師排課需求（**待開發**） | — | ✓ | ✓ | ✓ |
| 管理自己的課程志願 | — | — | ✓ | ✓ |
| 管理所有課程、正式排課與拖曳調課 | — | — | — | ✓ |
| 管理教室、審核借用、借出歸還、審核帳號 | — | — | — | ✓ |

> 「學生代教師排課需求」只是代為提交，**不使學生取得 `teacher` 角色**；是否接受委託由教師或管理員確認。

### 4.2 現有 `users` 表

| 欄位 | PostgreSQL 型態 | 說明 |
|---|---|---|
| `id` | `INTEGER GENERATED ALWAYS AS IDENTITY` | 主鍵 |
| `username` | `VARCHAR(20)` | 唯一帳號；現行 API 驗證為 **4–20 碼英數** |
| `password` | `TEXT` | **現行程式以明文儲存（待修正為密碼雜湊）** |
| `name` | `TEXT` | 姓名 |
| `role` | `TEXT` | `student` / `teacher` / `admin` |
| `status` | `TEXT` | `pending` / `active` / `rejected` |
| `review_comment` | `TEXT` | 退件原因 |
| `reviewed_at` | `TIMESTAMP(0)` | 最後審核時間 |
| `created_at` | `TIMESTAMP(0)` | 申請時間 |

自行註冊只能選 `student` 或 `teacher`，經管理員審核後才可登入。被退件者可修改姓名／身分後重新申請。管理員可以直接建立包含管理員身分的帳號。

### 4.3 現有共用 API（前綴 `/api/auth`）

| Method | 路徑 | 權限與說明 |
|---|---|---|
| GET | `/config` | 公開，查詢是否開放自行註冊 |
| POST | `/register` | 公開，送出 `username`、`password`、`name`、`role` |
| POST | `/login` | 公開，登入；`pending`、`rejected` 回傳 403 |
| POST | `/reapply` | 退件者重送申請 |
| POST | `/logout` | 登出、清除 Session |
| GET | `/me` | 登入者資訊 |
| GET | `/users` | 管理員帳號清單，可按 `status` 篩選 |
| POST | `/users` | 管理員直接新增帳號 |
| POST | `/users/{id}/approve` | 管理員核准，可更正身分 |
| POST | `/users/{id}/reject` | 管理員退件，原因必填 |

後端共用 `get_current_user(request)`、`check_login(request)`、`check_role(request, *roles)`；現行程式從 Session 讀取使用者 ID、姓名及角色。**待修正：敏感操作須重新查資料庫確認 `status='active'` 與最新角色，不能永遠相信過期的 Session 角色。**

統一 HTTP 錯誤：400 參數／狀態錯誤；401 未登入；403 權限不足；404 查無資源；409 建議用於教室或庫存占用衝突（**新模組約定**）。

## 五、Space 模組規格

### 5.1 現有共用 `spaces` 表

| 欄位 | 型態 | 說明 |
|---|---|---|
| `id` | `INTEGER GENERATED ALWAYS AS IDENTITY` | 三模組唯一教室 ID |
| `code` | `TEXT UNIQUE` | 教室編號，如 `203` |
| `name` | `TEXT` | 顯示名稱 |
| `capacity` | `INTEGER` | 容納人數，大於 0 |

Space 組員負責管理教室基本資訊、360° 全景、平面圖及教室位置。需要樓層、設備、全景資源、座標、`is_active` 等擴充欄位時，**先與其他兩位確認 Migration**，不要直接覆寫 `core/database.py` 建表流程。

### 5.2 必要行為

- 所有人（含訪客）可查教室基本資訊及 360°、平面圖；管理員可增、修、停用教室。
- Booking 與 Course 使用 `spaces.id` 外鍵，不自行再建立教室主表。
- 有歷史借用或課程的教室不應直接硬刪除；應停用，避免參照失效。
- 選擇教室後可導向 Booking，並帶入教室 ID（由前端連結完成即可）。

## 六、Booking 模組規格（已實作）

### 6.1 申請、權限邊界與審核

- 登入且 `active` 才能申請；開放預約時段為 **`08:00–22:00`（半小時為單位）**，**禁止預約過去日期與時間**。
- **雙模式預約**：
  - **借用教室（`space_and_items`）**：自動帶入對應教室鑰匙並可加借設備，核准後正式占用教室時段。
  - **僅借用物品／鑰匙（`items_only`）**：例如東西遺留在教室只借鑰匙、或單借投影筆／筆電，不佔用教室時段，僅檢查物品庫存。
- **資管系權限邊界**：可查詢全管院 34 間啟用教室的借用與正式排課狀況，但**僅資管系管轄教室（`203`、`204`、`441`、`443`）開放於本系統送出教室借用申請**；其餘非本系教室標示「僅供查詢」，如需借用請向管院院辦或所屬系辦辦理。
- **實際用途說明與審核／退件意見皆為選填**。
- **介面操作**：支援 **日視圖（橫向比較全部教室）**、**週視圖（單一教室 7 天）**、**雙月迷你月曆**、**長按拖移空白時段自動填表**，以及與 Space 的雙向導頁（`/booking/?space_id=...` 與「教室平面圖與 360°」按鈕）。
- 一般申請以**提交時間**先後排列與優先審查，**不是自動先搶先贏**；管理員仍須核對衝突並核准或退件。
- 不同使用者可申請相同教室及重疊時段；`pending` 申請不占用教室，也不阻擋其他待審核申請。
- 同一帳號對相同教室、重疊時段已有 `pending`／`approved`／`checked_out` 有效申請時，不得再次重複申請。
- 已正式排定課程（`course_schedules.status = 'approved'`，含單週例外）的時段不得核准一般借用，並於週曆／日曆顯示為青綠色「正式排課占用」色塊。
- 審核核准於單一資料庫交易內以 `SELECT ... FOR UPDATE` 鎖定教室與物品列，衝突回傳 `409`。
- 使用者可自行取消自己的 `pending`；已 `approved` 需由管理員取消。
- 管理員分頁內建 **物品庫存管理 UI**，可新增、編輯、啟用或停用公用設備與鑰匙總量。

### 6.2 教師代借與正式課程

- 申請表填寫「用途類型」、「用途說明」，代教師申請時附「委託教師」（可選，依有無代辦決定）。
- **會議、講座、研討等非正式課程**：不論誰提出，走 Booking 一般審核；學生代借不額外加權。
- **正式授課、補課、整學期固定課程**：不在 Booking 建立正式借用，應導向 Course 的「學生代教師排課需求」流程（第七節）。
- 用途須由管理員核對；若申請類型填錯，請申請者更正／改走正確流程，不得用文字「代老師」直接取得排課權限。

### 6.3 物品與領用歸還

- 物品至少有名稱、總量；每筆申請可包含多個物品及各自數量。
- 庫存依**借用日期與時段**計算已核准／已借出的同時段預留量；待審核不先保留數量。
- 核准時若可用庫存不足，不得核准；若部分項目不足，第一版採**整筆退回協調**，不自動核准超量。
- 管理員登記鑰匙及物品借出、確認歸還，保留實際數量與時間。當發生未歸還或數量異常，標記待管理員處理。
- 使用者可查看自己的借用紀錄；管理員可查看全部、排序與審核意見。

### 6.4 狀態（Booking 專用）

| status | 說明 | 對指定使用時段是否形成有效占用 |
|---|---|---|
| `pending` | 待審核 | 否 |
| `approved` | 已核准 | 是 |
| `rejected` | 已退件 | 否 |
| `cancelled` | 已取消 | 否 |
| `checked_out` | 已借出 | 是 |
| `returned` | 已歸還 | **保留歷史使用紀錄**，不可將過去已使用時段視為從未占用 |

狀態轉換：`pending → approved/rejected/cancelled`；`approved → checked_out/cancelled（管理員）`；`checked_out → returned（管理員）`。已歸還不可直接刪除歷史。

## 七、Course 模組規格（已實作）

### 7.1 課程、志願與正式排課

- 採用三頁籤工作區：「週日曆與衝突清單」、「課程管理與新增排課」、「代教師排課需求」。
- 教師可新增、查看、修改、刪除**自己的**課程（`GET/POST/PUT/DELETE /api/course/courses`）與 `pending` 排課志願；不得修改他人課程或已核定正式課程。
- 管理員可管理所有課程、指派教師、透過 `GET /api/course/conflicts` 查看全系衝突清單（教師登入時僅顯示與自己課程相關之衝突），並透過**拖曳（drag and drop）**調整日期或彈窗編輯時段／教室。
- 正式排課與衝突檢查直接讀取 `booking_requests`，不可覆蓋已核准／已借出之一般借用。
- 教師提出的志願允許相互衝突，**不直接占用**教室；管理員協調後才正式排定。
- 支援 `single`（指定日期）及 `weekly`（每週固定、指定學期起訖日期與星期）兩種排課。
- 管理員可調整**整學期固定時段**，或只調整**某一週**；後者用單週例外紀錄，不可不小心改動其他週。
- 單週移動時需解除原日期／時段占用、建立新日期／時段占用；單週取消則只解除該次占用。週日曆反映最後有效結果。
- 修改已正式排定課程的時間或教室，必須重新檢查其他正式課程、已核准借用；教師可提出調整需求，但不可繞過管理員的正式衝突確認。

### 7.2 學生協助教師提出正式排課需求（額外整合功能）

1. 使用者選擇「正式授課／補課」時，系統進入 Course 排課需求表單，不建立 Booking 一般借用。
2. 學生填寫委託教師、課程名稱、`single/weekly`、希望教室及日期時間；保留 `requested_by_user_id`。
3. 建立「待確認」需求，**不占用教室**、學生無法直接變更教師的正式課程。
4. 管理員或對應教師確認委託及用途；如資料不完整，可退回或要求更正。
5. 管理員與其他教師志願、已核准借用及正式課程檢查並協調，完成後才轉為正式排課。
6. 即使學生代教師提交，也**不因帳號變為教師權限**；日後只有被指派的教師及管理員可操作相應課程。

> 這項「學生代教師提交需求」是本組追加功能，**不是 `first` 公版已完成的功能，也不是老師簡報強制指定的介面**。Course 組員需在實作前確認與 Booking 的導頁欄位。

### 7.3 期間與單週例外（建議結構）

- `course_courses`：課程名稱、教師 `teacher_id`、基本資料。
- `course_schedules`：`course_id`、`space_id`、`schedule_type`、`usage_date`（single）、`start_date/end_date/weekday`（weekly）、`start_time/end_time`、`status`（志願／正式）。
- `course_schedule_exceptions`：原 `schedule_id`、`original_date`、`action`（取消／移動）、`new_date`、`new_space_id`、`new_start_time/new_end_time` 等。**以原日期識別特定週次**，避免一週調課影響其他週。
- `course_delegated_requests`（新增功能）：`requested_by_user_id`、`teacher_id`、用途／課程、排課類型、希望時間及教室、狀態、確認／處理者。

上述是**建議資料表契約，尚未存在於公版**。各模組可增加內部欄位，但不可擅自更改共用欄位含義。

## 八、跨模組資料契約與衝突判斷（必須共同遵守）

### 8.1 共用欄位與格式

| 欄位／概念 | 統一規則 |
|---|---|
| `space_id` | `INTEGER`，外鍵到 `spaces.id`；不可只靠教室名稱比對 |
| `user_id`／`teacher_id` | 外鍵到共用 `users.id` |
| `usage_date` | 日期 `YYYY-MM-DD`，單日借用／單次課程 |
| `start_time`、`end_time` | `HH:MM`、24 小時制；`start_time < end_time`；第一版不跨午夜 |
| `created_at` | 申請時間，用於排序；以資料庫建立時間為準，不相信前端自報時間 |
| `schedule_type` | Course 使用 `single`、`weekly` |
| `start_date`、`end_date` | 每週固定課程的起訖日期，包含首尾日期 |
| `weekday` | ISO 1–7（週一為 1，週日為 7） |
| `original_date` | 每週課程某一週的原定日期，例外處理須依此識別 |
| `status` | **各模組狀態獨立定義**；不可直接把 Booking 狀態套到 Course |
| 時區 | `Asia/Taipei`；目前公版資料表用本地 `TIMESTAMP(0)`，不要自行混用 UTC 字串 |

**時間重疊判斷：** `A.start_time < B.end_time AND B.start_time < A.end_time`；10:00–12:00 與 12:00–14:00 不重疊。教室判斷須同時看日期與 `space_id`。

### 8.2 什麼時候占用教室？

| 需求 | 可以並存／重疊？ | 正式占用？ |
|---|---|---|
| Booking `pending` | 與其他待審核、教師志願可以並存 | 否 |
| Course 志願與學生代教師「待確認」 | 可以並存；管理員協調 | 否 |
| Booking `approved`／`checked_out` | 不可與其他有效占用重疊 | 是 |
| Course 已正式排定 | 不可與其他有效占用重疊 | 是 |
| Booking `returned` | 保留已完成的歷史使用時段 | 歷史紀錄保留 |

### 8.3 共用查詢與並行控制約定

**目前尚無 `core/availability.py`。** 建議由共用 Core 負責人新增一個供 Booking、Course 呼叫的查詢服務，對外契約先固定為：

- 輸入：`space_id`、`usage_date`（或日期區間）、`start_time`、`end_time`，必要時排除正在修改的原紀錄 ID。
- 輸出：占用衝突清單，至少包含來源 `booking/course`、紀錄 ID、實際日期、起訖時間、占用狀態；**區分「正式占用」與「待處理需求」**。
- Course 需提供可被共用查詢使用的**有效課程實際日期**：把 weekly 依日期展開，套用單週取消／移動例外，避免同一堂課雙重占用。
- Booking 核准、Course 正式排課與管理員拖曳調課均須使用同一套規則，且**在資料庫同一交易內重新檢查**。
- PostgreSQL 可在操作時鎖定該教室的 `spaces` 列（例如 `SELECT ... FOR UPDATE`），讓同教室核准與排課依序執行，再做檢查及寫入；資源有多項時應固定鎖定順序，降低死鎖風險。
- 發現衝突時回傳 HTTP 409，前端顯示衝突原因，不可只依據瀏覽器先前查到的空閒狀態直接核准。

**模組責任：** Course 維護課程、週期和單週例外；Booking 維護借用及物品；共用時段檢查由 Core 整合。跨模組不得直接修改對方的業務狀態。開發共用服務之前，需在同一 PR 中共同審核介面及所需資料表。

## 九、共用前端公版與 API 約定

### 9.1 已有前端公版（沿用，不重做）

- `www/common/common.css`：`.container`、`.card`、`.btn`、`.btn-secondary`、`.btn-danger`、`.btn-small`、`.form-group`、`.table`、`.message`、`.tag`、`.tabs`、`.hidden` 等。
- `www/common/common.js`：`renderNavbar()`、`requireLogin(roles)`、`goToLogin()`、`api(url, {method, data})`、`escapeHtml()`、`showMessage()`、`ROLE_NAMES`、`STATUS_NAMES`。
- `api()` 目前會將 `data` 轉成 `FormData`，因此既有 `/api/auth` 用 `Form()` 收資料；新模組可沿用此方式，**若要改 JSON request，必須另外明確約定，不得假設共用函式會自動送 JSON**。
- 每個模組頁面放在 `www/<module>/`，入口是 `index.html`；先引入共用 CSS/JS，再引入自己的 CSS/JS。不要複製第二份導覽列、登入頁或帳號系統。
- 使用者輸入若插入 `innerHTML`，須先適當跳脫文字；涉及 HTML 屬性或 URL 也需做情境對應的安全處理。

### 9.2 前端引用範例

```html
<link rel="stylesheet" href="/common/common.css">
<link rel="stylesheet" href="/booking/booking.css">
<script src="/common/common.js"></script>
<script src="/booking/booking.js"></script>
```

### 9.3 新模組 API 路徑

- Space 前綴 `/api/space`；Booking 前綴 `/api/booking`；Course 前綴 `/api/course`。**路由空殼已存在，具體 CRUD 端點尚未實作**。
- 各模組自行定義端點前，先確定對外的 `space_id`、時間格式、`status`、衝突回覆格式；避免其他模組依不穩定欄位開發。
- 頁面隱藏按鈕不是權限控制；所有新增、修改、核准、退件及拖曳操作必須由後端驗證身分及權限。

## 十、Git 分支、資料庫變更與整合流程

1. **先審核 `first` 的共用骨架、README 與啟動結果，再合併到 `main`。** PR 合併後各組員才從最新版 `main` 建立功能分支。
2. 分支：`feature/space`、`feature/booking`、`feature/course`；共享修正另開 `feature/core-xxx`。
3. 各人主要修改自己的 `modules/<module>/`、`www/<module>/`；不得直接改別人的業務狀態／資料表。
4. 修改 `core/`、`main.py`、`www/common/`、`users`、`spaces`、共用 API 或共用占用服務前，須三人先協調並經 Pull Request 審查。
5. 以小功能 Commit、開 PR、由至少另一位組員 Review；合併前執行相關測試。定期把 `main` 合回自己的分支（`git merge main`）。
6. **不要提交 `.env`、本機資料庫備份或任何真實帳密**；不要用 `reset` 解決多人資料表版本不一致，改使用有版本紀錄的遷移 SQL。
7. 共用變更在合併時要跑 Booking／Course 整合測試，不能只看 Git 無衝突。

## 十一、安全性與目前技術債（開發公版需知）

`first` 目前是**課堂原型**，不是可公開部署的安全版本，下列事項請列為 Core 優先修正工作：

- `users.password` 現在是**明文**，登入 SQL 直接用帳號與明文比對；必須改密碼雜湊，升級時處理既有測試帳號。
- `SECRET_KEY` 目前有程式內固定預設值；正式部署時強制使用環境變數，Cookie 使用 HTTPS、Secure 等設定。
- `get_current_user()` 現在只讀 Session，未即時查 DB 帳號狀態與角色；需防止帳號被退件、停用或角色更改後仍沿用舊 Session 權限。
- 使用 Cookie Session 的狀態變更路由需加 CSRF 防護，並驗證來源；單靠 Session 簽章不足。
- `core/database.py` 的資料庫連線錯誤會回顯完整 `DATABASE_URL`；需遮蔽密碼，避免洩漏。
- 登入、註冊與重新申請建議增設速率限制；測試帳號及 `1234` 密碼禁止外部環境使用。
- SQLite 舊規格已淘汰；程式為 PostgreSQL，不得依舊文件建立 `app.db`。

## 十二、驗收測試清單（完成前不得宣稱全部通過）

### 12.1 共用公版（`first` 合併前至少手動測試）

- [ ] PostgreSQL 能連線，`uv sync`、`uv run fastapi dev main.py` 可啟動。
- [ ] 首頁、登入、註冊、管理員帳號管理頁正常載入。
- [ ] `admin` 可登入、查看與核准註冊申請；`pending`、`rejected` 不可正常登入。
- [ ] 學生無法呼叫管理員 API；登出後無法存取需要登入的 API。
- [ ] `/api/space`、`/api/booking`、`/api/course` 空殼 Router 已掛載（目前沒有功能端點是正常的）。
- [ ] `.env` 沒有被加入 Git；本機使用的是測試資料庫。
- [ ] README 中「已實作／待開發」標示與現有程式一致。

### 12.2 三模組完成後整合驗收

- [ ] Space 公開查詢、360° 全景、教室平面圖，管理員可維護教室。
- [ ] Space 新增或停用教室，Booking／Course 選單正確同步。
- [ ] 不同使用者可提交同教室、同時段的待審核借用；同帳號相同教室重疊申請不能重複建立。
- [ ] 管理員依送出時間審核，核准時阻止重疊占用；其他衝突待審核案件可正確處理。
- [ ] 學生一般借用、教師一般借用、學生代教師一般借用均不自動取得特別優先權。
- [ ] 學生代教師正式授課需求進 Course，管理員／教師確認前不占用；學生不可修改教師正式課程。
- [ ] 單次課程、每週固定課程皆可排課與顯示週日曆。
- [ ] 整學期調課正確更新整段期間；單週調課僅移除原週次並建立新週次占用。
- [ ] 教師志願可衝突；正式課程不得與其他正式課程或已核准借用重疊。
- [ ] 待審核借用與教師排課需求衝突時，管理員可協調，不自動刪除或退件。
- [ ] 已核准借用不可被後續正式排課或拖曳調課覆蓋。
- [ ] 管理員可用拖曳（drag and drop）改課程日期與時間，遇衝突阻止提交。
- [ ] 待審核可自行取消，核准後須管理員處理；借出、歸還與歷史紀錄完整。
- [ ] 多項物品同時段數量不足不能核准超借。
- [ ] 兩個管理員同時操作，仍不會造成同教室時段重複核准／排課。
- [ ] 各模組完整使用同一套登入、教室主表與前端公版。

## 十三、合併 `first` 前的最終確認

- 目前 `first` 的定位是**共用功能基礎公版**，不是已經完成三大模組功能的成品。
- **可以作為下一階段三人分支開發起點**，但需先在 `first` 更新本 README，並在自己的 PostgreSQL 環境確認初始化、登入及帳號審核流程正常。
- 核准／正式排課的共用服務、完整 Booking／Course DB 表及單週調課是**待開發**；先固定本文件第八節契約，再讓 Agent 開發。
- 密碼雜湊、Session 角色更新、CSRF 與 DB 連線資訊遮蔽屬於 Core 的待修事項，不應誤認已完成。公開部署前必須修正。
- 完成 `first` → `main` 合併後，三位組員應各自建立功能分支；不得同時直接推送業務程式到 `main`。

**驗收的核心原則：需求可以重疊，但正式占用不得重疊；一般借用先申請先審核，正式排課由管理員協調；已核准的使用權不被後續需求覆蓋。**


## 十四、公版操作補充（整合自舊版 `README_local.md`）

> 這一節保留舊版本機開發說明中有用、但未在前面完整展開的操作細節。以本份 README 為唯一規格來源；舊 `README_local.md` 不應再作為另一份有效需求文件。

### 14.1 帳號申請與重新審核流程

```text
學生／教師申請帳號
       ↓
    pending
   ├─ 管理員核准 → active → 可以登入
   └─ 管理員退件 → rejected → 修改資料後重新申請 → pending
```

- 自行註冊只能選 `student` 或 `teacher`；不能自行註冊為 `admin`。
- 管理員可核准、退件、填寫理由，並可直接新增含 `admin` 身分的帳號。
- 要暫停自行註冊，編輯 `core/config.py`：

```python
ALLOW_SELF_REGISTER = False
```

此設定會關閉註冊 API，前端依 `/api/auth/config` 回覆隱藏註冊入口。**這是既有公版可用的開關，不需要各模組自行重建。**

### 14.2 既有帳號登入與錯誤回覆

目前帳號尚未核准或已退件時，登入 API 會回傳 HTTP 403，`detail` 可能包含下列結構：

```json
{"message": "帳號審核中，請等候管理員審核", "status": "pending"}
```

```json
{"message": "帳號申請未通過審核", "status": "rejected", "comment": "退件原因", "name": "...", "role": "..."}
```

> 上面是 `detail` 物件的範例，不一定是整個 HTTP 回應的最外層 JSON。各模組錯誤處理應先以既有 `api()` 行為為準，避免重複解析錯誤內容。

### 14.3 後端資料庫、權限與前端公版使用範例

後端 SQL 查詢請統一使用 `core.database.get_connection()` 與 PostgreSQL `%s` 參數，不得自行拼接使用者輸入：

```python
from core.database import get_connection

with get_connection() as conn:
    rows = conn.execute(
        "SELECT * FROM spaces WHERE id = %s",
        (space_id,),
    ).fetchall()
```

目前共用權限檢查範例：

```python
from core.auth import get_current_user, check_login, check_role

user = get_current_user(request)             # 公開頁面：未登入回 None
user = check_login(request)                  # 必須登入
user = check_role(request, "teacher", "admin")  # 限教師／管理員
```

> 上述函式目前由 Session 取得角色；在 Core 安全性修正完成前，不應假設帳號角色變更會立即反映。新增模組的敏感操作應由後端驗證權限。

前端以 `common.js` 的 `api(url, { method, data })` 送出表單資料，使用 `renderNavbar()`、`requireLogin()`、`goToLogin()`、`showMessage()`、`escapeHtml()`；使用 `common.css` 提供的 `.container`、`.card`、`.btn`、`.form-group`、`.table`、`.tag` 等樣式。新的 API 若改用 JSON 請先約定，不得假定既有 `api()` 會自動傳 JSON。

### 14.4 共用帳號的本機手動測試順序

1. 訪客開啟首頁，可看見登入與註冊入口。
2. 未登入進入帳號管理頁，應導向登入頁；直接呼叫管理員 API 也須被拒絕。
3. 申請一個教師帳號，確認進入 `pending`。
4. 以待審核帳號登入，確認顯示審核中，且不能取得正式登入狀態。
5. 以 `admin` 登入，在帳號管理找到新申請。
6. 退件並填寫原因，確認狀態為 `rejected`。
7. 用退件帳號登入，確認顯示原因並允許修正資料後重新申請。
8. 以 `admin` 核准重新申請，確認使用者可登入，導覽列顯示正確角色。
9. 以 `admin` 直接新增測試帳號，確認新帳號可登入。
10. 以 `student1` 登入，確認無法瀏覽或呼叫管理員限定功能。

以上是**待執行的手動驗收步驟**，不代表這些測試已經完成。

### 14.5 原始測試教室資料

| 教室編號 | 容納人數 |
|---|---:|
| 203 | 40 |
| 204 | 40 |
| 441 | 10 |
| 443 | 12 |

這些是公版的初始化測試資料，並非正式管院教室清冊。空間主表後續由 Space 模組維護，Booking 與 Course 只共用其 `spaces.id`。
