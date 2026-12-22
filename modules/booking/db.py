# ==========================================================
# modules/booking/db.py
# 功能：空間/物品預約借用模組的資料表與測試資料
#
# 資料表：
#   - booking_items         可借用物品與各教室鑰匙主檔
#   - booking_requests      空間/物品借用申請主表
#   - booking_request_items 借用申請所包含的物品明細
# ==========================================================

from datetime import date, time, timedelta

from core.database import get_connection


def create_tables():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS booking_items (
                id             INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                name           TEXT NOT NULL UNIQUE,
                item_type      TEXT NOT NULL DEFAULT 'equipment'
                               CHECK (item_type IN ('key', 'equipment')),
                space_id       INTEGER REFERENCES spaces(id),
                total_quantity INTEGER NOT NULL CHECK (total_quantity >= 0),
                is_active      BOOLEAN NOT NULL DEFAULT TRUE,
                created_at     TIMESTAMP(0) NOT NULL DEFAULT LOCALTIMESTAMP(0)
            )
        """)

        conn.execute("""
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
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_booking_requests_space_date_status
            ON booking_requests (space_id, usage_date, status)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_booking_requests_user_date
            ON booking_requests (user_id, usage_date)
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS booking_request_items (
                id                  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                booking_id          INTEGER NOT NULL REFERENCES booking_requests(id) ON DELETE CASCADE,
                item_id             INTEGER NOT NULL REFERENCES booking_items(id),
                requested_qty       INTEGER NOT NULL CHECK (requested_qty > 0),
                actual_checkout_qty INTEGER,
                actual_return_qty   INTEGER,
                UNIQUE (booking_id, item_id)
            )
        """)


def insert_test_data():
    with get_connection() as conn:
        # 1. 僅為本系管理的預設教室（203、204、441、443）建立對應鑰匙，其餘教室鑰匙由管理員於物品管理介面自行新增
        spaces = conn.execute(
            "SELECT id, code FROM spaces WHERE code = ANY(%s) ORDER BY id",
            (["203", "204", "441", "443"],),
        ).fetchall()
        for space in spaces:
            key_name = f"{space['code']} 教室鑰匙"
            conn.execute(
                """
                INSERT INTO booking_items (name, item_type, space_id, total_quantity)
                VALUES (%s, 'key', %s, 1)
                ON CONFLICT (name) DO NOTHING
                """,
                (key_name, space["id"]),
            )

        # 2. 建立常用借用物品
        default_equipment = [
            ("投影筆", 5),
            ("筆記型電腦", 3),
            ("HDMI 轉接頭", 4),
            ("延長線", 4),
            ("無線麥克風組", 2),
        ]
        for name, qty in default_equipment:
            conn.execute(
                """
                INSERT INTO booking_items (name, item_type, space_id, total_quantity)
                VALUES (%s, 'equipment', NULL, %s)
                ON CONFLICT (name) DO NOTHING
                """,
                (name, qty),
            )

        # 3. 僅在無借用資料時寫入範例借用，避免每次重啟重複新增
        existing = conn.execute("SELECT COUNT(*) AS cnt FROM booking_requests").fetchone()
        if existing["cnt"] > 0:
            return

        users = {
            row["username"]: row["id"]
            for row in conn.execute("SELECT id, username FROM users").fetchall()
        }
        space_map = {
            row["code"]: row["id"]
            for row in conn.execute("SELECT id, code FROM spaces").fetchall()
        }
        item_map = {
            row["name"]: row["id"]
            for row in conn.execute("SELECT id, name FROM booking_items").fetchall()
        }

        if not {"student1", "student2", "teacher1", "admin"}.issubset(users.keys()):
            return
        if not {"203", "204"}.issubset(space_map.keys()):
            return

        today = date.today()
        tomorrow = today + timedelta(days=1)
        day_after = today + timedelta(days=2)

        # 範例 1：已核准的教室借用（含 203 教室鑰匙 + 投影筆）
        req1 = conn.execute(
            """
            INSERT INTO booking_requests (
                user_id, request_type, space_id, usage_date, start_time, end_time,
                purpose_type, purpose_detail, status, review_comment, reviewed_by, reviewed_at
            )
            VALUES (%s, 'space_and_items', %s, %s, %s, %s, 'meeting', '專題小組討論會議', 'approved', '準時歸還鑰匙', %s, LOCALTIMESTAMP(0))
            RETURNING id
            """,
            (users["student1"], space_map["203"], tomorrow, time(10, 0), time(12, 0), users["admin"]),
        ).fetchone()
        for item_name, qty in [("203 教室鑰匙", 1), ("投影筆", 1)]:
            if item_name in item_map:
                conn.execute(
                    "INSERT INTO booking_request_items (booking_id, item_id, requested_qty) VALUES (%s, %s, %s)",
                    (req1["id"], item_map[item_name], qty),
                )

        # 範例 2：待審核的教室借用（與範例 1 同日錯開時段）
        req2 = conn.execute(
            """
            INSERT INTO booking_requests (
                user_id, request_type, space_id, usage_date, start_time, end_time,
                purpose_type, purpose_detail, delegated_teacher_id, status
            )
            VALUES (%s, 'space_and_items', %s, %s, %s, %s, 'seminar', '協助王老師舉辦專題講座', %s, 'pending')
            RETURNING id
            """,
            (users["student2"], space_map["203"], tomorrow, time(14, 0), time(16, 0), users["teacher1"]),
        ).fetchone()
        for item_name, qty in [("203 教室鑰匙", 1), ("無線麥克風組", 1)]:
            if item_name in item_map:
                conn.execute(
                    "INSERT INTO booking_request_items (booking_id, item_id, requested_qty) VALUES (%s, %s, %s)",
                    (req2["id"], item_map[item_name], qty),
                )

        # 範例 3：只借鑰匙（東西忘在 204 教室，不佔用教室）
        req3 = conn.execute(
            """
            INSERT INTO booking_requests (
                user_id, request_type, space_id, usage_date, start_time, end_time,
                purpose_type, purpose_detail, status
            )
            VALUES (%s, 'items_only', NULL, %s, %s, %s, 'item_only', '水壺遺留在 204 教室，借鑰匙開門取回', 'pending')
            RETURNING id
            """,
            (users["student1"], day_after, time(9, 0), time(9, 30)),
        ).fetchone()
        if "204 教室鑰匙" in item_map:
            conn.execute(
                "INSERT INTO booking_request_items (booking_id, item_id, requested_qty) VALUES (%s, %s, 1)",
                (req3["id"], item_map["204 教室鑰匙"]),
            )
