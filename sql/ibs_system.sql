-- ==========================================================
-- 管院空間管理系統（資訊管理學系）PostgreSQL 完整資料庫結構與初始資料
-- 檔案：sql/ibs_system.sql
-- 適用資料庫：PostgreSQL 14+（資料庫名稱建議：ibs_system）
--
-- 使用方式：
--   1. 先建立資料庫：CREATE DATABASE ibs_system;
--   2. 匯入此檔案：  psql -U postgres -d ibs_system -f sql/ibs_system.sql
--   3. 啟動 FastAPI（uv run fastapi dev main.py）時，系統亦會自動補齊
--      全院官方樓層平面圖與空間清冊（modules/space/official_catalog.json）。
-- ==========================================================

SET timezone = 'Asia/Taipei';

-- ==========================================================
-- 一、共用核心資料表（Core）
-- ==========================================================

-- 1. 使用者帳號表（三模組共用）
CREATE TABLE IF NOT EXISTS users (
    id             INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username       VARCHAR(20) NOT NULL UNIQUE,   -- 帳號（4~20 碼英數）
    password       TEXT NOT NULL,                 -- 密碼（作業用）
    name           TEXT NOT NULL,                 -- 姓名
    role           TEXT NOT NULL
                   CHECK (role IN ('student', 'teacher', 'admin')),
    status         TEXT NOT NULL DEFAULT 'pending'
                   CHECK (status IN ('pending', 'active', 'rejected')),
    review_comment TEXT NOT NULL DEFAULT '',      -- 退件原因
    reviewed_at    TIMESTAMP(0),                  -- 最後審核時間
    created_at     TIMESTAMP(0) NOT NULL DEFAULT LOCALTIMESTAMP(0)
);

-- 2. 空間主表（Space 負責維護，Booking / Course 共用參照）
CREATE TABLE IF NOT EXISTS spaces (
    id       INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code     TEXT NOT NULL UNIQUE,                -- 教室編號（如 203、204、441、443）
    name     TEXT NOT NULL,                       -- 顯示名稱
    capacity INTEGER NOT NULL CHECK (capacity > 0)
);

-- ==========================================================
-- 二、管院空間查詢模組（Space）
-- ==========================================================

-- 3. 樓層與官方平面圖
CREATE TABLE IF NOT EXISTS space_floors (
    id         INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    plan_url   TEXT NOT NULL DEFAULT '',
    source     TEXT NOT NULL DEFAULT '',
    is_demo    BOOLEAN NOT NULL DEFAULT FALSE
);

-- 4. 教室詳細資訊與平面圖座標
CREATE TABLE IF NOT EXISTS space_details (
    space_id          INTEGER PRIMARY KEY REFERENCES spaces(id) ON DELETE CASCADE,
    floor_id          INTEGER REFERENCES space_floors(id) ON DELETE RESTRICT,
    description       TEXT NOT NULL DEFAULT '',
    equipment         TEXT NOT NULL DEFAULT '',
    source            TEXT NOT NULL DEFAULT '',
    is_demo           BOOLEAN NOT NULL DEFAULT FALSE,
    is_active         BOOLEAN NOT NULL DEFAULT TRUE,
    marker_x          DOUBLE PRECISION,
    marker_y          DOUBLE PRECISION,
    space_type        TEXT NOT NULL DEFAULT '',
    is_bookable       BOOLEAN NOT NULL DEFAULT FALSE,
    booking_source    TEXT NOT NULL DEFAULT '',
    capacity_verified BOOLEAN NOT NULL DEFAULT TRUE,
    catalog_name      TEXT,
    catalog_capacity  INTEGER,
    CHECK (
        (marker_x IS NULL AND marker_y IS NULL)
        OR (
            floor_id IS NOT NULL
            AND marker_x IS NOT NULL
            AND marker_y IS NOT NULL
            AND marker_x BETWEEN 0 AND 100
            AND marker_y BETWEEN 0 AND 100
        )
    )
);

CREATE INDEX IF NOT EXISTS space_details_floor_idx
    ON space_details (floor_id);

-- 5. 教室照片與 360° 全景媒體
CREATE TABLE IF NOT EXISTS space_images (
    id       INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    space_id INTEGER NOT NULL REFERENCES spaces(id) ON DELETE CASCADE,
    kind     TEXT NOT NULL CHECK (kind IN ('photo', 'panorama')),
    url      TEXT NOT NULL,
    caption  TEXT NOT NULL DEFAULT '',
    source   TEXT NOT NULL DEFAULT '',
    is_demo  BOOLEAN NOT NULL DEFAULT FALSE,
    UNIQUE (space_id, kind, url)
);

-- 6. 官方空間清冊快取表
CREATE TABLE IF NOT EXISTS space_catalog (
    code     TEXT PRIMARY KEY,
    floor_id INTEGER NOT NULL REFERENCES space_floors(id),
    entry    JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS space_catalog_imports (
    edition TEXT PRIMARY KEY,
    report  JSONB NOT NULL
);

-- ==========================================================
-- 三、空間／物品預約借用模組（Booking）
-- ==========================================================

-- 7. 可借用物品與教室鑰匙主檔
CREATE TABLE IF NOT EXISTS booking_items (
    id             INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name           TEXT NOT NULL UNIQUE,
    item_type      TEXT NOT NULL DEFAULT 'equipment'
                   CHECK (item_type IN ('key', 'equipment')),
    space_id       INTEGER REFERENCES spaces(id),
    total_quantity INTEGER NOT NULL CHECK (total_quantity >= 0),
    is_active      BOOLEAN NOT NULL DEFAULT TRUE,
    created_at     TIMESTAMP(0) NOT NULL DEFAULT LOCALTIMESTAMP(0)
);

-- 8. 空間／物品借用申請主表
CREATE TABLE IF NOT EXISTS booking_requests (
    id                   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id              INTEGER NOT NULL REFERENCES users(id),
    request_type         TEXT NOT NULL DEFAULT 'space_and_items'
                         CHECK (request_type IN ('space_and_items', 'items_only')),
    space_id             INTEGER REFERENCES spaces(id),
    usage_date           DATE NOT NULL,
    start_time           TIME(0) NOT NULL,
    end_time             TIME(0) NOT NULL,
    purpose_type         TEXT NOT NULL,
    purpose_detail       TEXT NOT NULL,
    delegated_teacher_id INTEGER REFERENCES users(id),
    status               TEXT NOT NULL DEFAULT 'pending'
                         CHECK (status IN (
                             'pending', 'approved', 'rejected',
                             'cancelled', 'checked_out', 'returned'
                         )),
    review_comment       TEXT NOT NULL DEFAULT '',
    reviewed_by          INTEGER REFERENCES users(id),
    reviewed_at          TIMESTAMP(0),
    checked_out_by       INTEGER REFERENCES users(id),
    checked_out_at       TIMESTAMP(0),
    returned_by          INTEGER REFERENCES users(id),
    returned_at          TIMESTAMP(0),
    has_issue            BOOLEAN NOT NULL DEFAULT FALSE,
    issue_note           TEXT NOT NULL DEFAULT '',
    created_at           TIMESTAMP(0) NOT NULL DEFAULT LOCALTIMESTAMP(0),
    CHECK (start_time < end_time),
    CHECK (
        (request_type = 'space_and_items' AND space_id IS NOT NULL)
        OR (request_type = 'items_only' AND space_id IS NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_booking_requests_space_date_status
    ON booking_requests (space_id, usage_date, status);

CREATE INDEX IF NOT EXISTS idx_booking_requests_user_date
    ON booking_requests (user_id, usage_date);

-- 9. 借用申請物品明細（含領用與歸還數量紀錄）
CREATE TABLE IF NOT EXISTS booking_request_items (
    id                  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id          INTEGER NOT NULL REFERENCES booking_requests(id) ON DELETE CASCADE,
    item_id             INTEGER NOT NULL REFERENCES booking_items(id),
    requested_qty       INTEGER NOT NULL CHECK (requested_qty > 0),
    actual_checkout_qty INTEGER,
    actual_return_qty   INTEGER,
    UNIQUE (booking_id, item_id)
);

-- ==========================================================
-- 四、課程志願排課模組（Course）
-- ==========================================================

-- 10. 課程主表
CREATE TABLE IF NOT EXISTS course_courses (
    id          SERIAL PRIMARY KEY,
    course_name TEXT NOT NULL,
    teacher_id  INTEGER NOT NULL REFERENCES users(id),
    description TEXT,
    created_at  TIMESTAMP(0) DEFAULT CURRENT_TIMESTAMP
);

-- 11. 排課時段主表（單次 single / 每週固定 weekly）
CREATE TABLE IF NOT EXISTS course_schedules (
    id            SERIAL PRIMARY KEY,
    course_id     INTEGER NOT NULL REFERENCES course_courses(id) ON DELETE CASCADE,
    space_id      INTEGER NOT NULL REFERENCES spaces(id),
    schedule_type TEXT NOT NULL CHECK (schedule_type IN ('single', 'weekly')),
    usage_date    DATE,
    start_date    DATE,
    end_date      DATE,
    weekday       INTEGER CHECK (weekday BETWEEN 1 AND 7),
    start_time    TEXT NOT NULL,
    end_time      TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved')),
    created_by    INTEGER REFERENCES users(id),
    created_at    TIMESTAMP(0) DEFAULT CURRENT_TIMESTAMP
);

-- 12. 每週排課單週例外表（單週停課 cancel / 單週調課 move）
CREATE TABLE IF NOT EXISTS course_schedule_exceptions (
    id             SERIAL PRIMARY KEY,
    schedule_id    INTEGER NOT NULL REFERENCES course_schedules(id) ON DELETE CASCADE,
    original_date  DATE NOT NULL,
    action         TEXT NOT NULL CHECK (action IN ('cancel', 'move')),
    new_date       DATE,
    new_space_id   INTEGER REFERENCES spaces(id),
    new_start_time TEXT,
    new_end_time   TEXT,
    created_at     TIMESTAMP(0) DEFAULT CURRENT_TIMESTAMP
);

-- 13. 學生代教師提交排課需求表
CREATE TABLE IF NOT EXISTS course_delegated_requests (
    id                   SERIAL PRIMARY KEY,
    requested_by_user_id INTEGER NOT NULL REFERENCES users(id),
    teacher_id           INTEGER NOT NULL REFERENCES users(id),
    course_name          TEXT NOT NULL,
    purpose              TEXT NOT NULL,
    schedule_type        TEXT NOT NULL DEFAULT 'single' CHECK (schedule_type IN ('single', 'weekly')),
    space_id             INTEGER REFERENCES spaces(id),
    usage_date           DATE,
    start_date           DATE,
    end_date             DATE,
    weekday              INTEGER CHECK (weekday BETWEEN 1 AND 7),
    start_time           TEXT NOT NULL,
    end_time             TEXT NOT NULL,
    status               TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'confirmed', 'rejected')),
    handled_by           INTEGER REFERENCES users(id),
    created_at           TIMESTAMP(0) DEFAULT CURRENT_TIMESTAMP
);

-- ==========================================================
-- 五、預設測試資料（可重複執行，不重複新增）
-- ==========================================================

-- 預設帳號（密碼皆為 1234）
INSERT INTO users (username, password, name, role, status, review_comment) VALUES
    ('admin',     '1234', '系統管理員', 'admin',   'active',   ''),
    ('teacher1',  '1234', '王老師',     'teacher', 'active',   ''),
    ('student1',  '1234', '林同學',     'student', 'active',   ''),
    ('student2',  '1234', '陳同學',     'student', 'active',   ''),
    ('pending1',  '1234', '張同學',     'student', 'pending',  ''),
    ('rejected1', '1234', '李同學',     'teacher', 'rejected', '身分不符，請確認')
ON CONFLICT (username) DO NOTHING;

UPDATE users
SET reviewed_at = LOCALTIMESTAMP(0)
WHERE username = 'rejected1' AND reviewed_at IS NULL;

-- 資管系管轄預設教室（203、204、441、443）
INSERT INTO spaces (code, name, capacity) VALUES
    ('203', '203 教室', 40),
    ('204', '204 教室', 40),
    ('441', '441 教室', 10),
    ('443', '443 教室', 12)
ON CONFLICT (code) DO NOTHING;

-- 資管系教室鑰匙
INSERT INTO booking_items (name, item_type, space_id, total_quantity)
SELECT s.code || ' 教室鑰匙', 'key', s.id, 1
FROM spaces s
WHERE s.code IN ('203', '204', '441', '443')
ON CONFLICT (name) DO NOTHING;

-- 常用公用設備
INSERT INTO booking_items (name, item_type, space_id, total_quantity) VALUES
    ('投影筆',       'equipment', NULL, 5),
    ('筆記型電腦',   'equipment', NULL, 3),
    ('HDMI 轉接頭',  'equipment', NULL, 4),
    ('延長線',       'equipment', NULL, 4),
    ('無線麥克風組', 'equipment', NULL, 2)
ON CONFLICT (name) DO NOTHING;
