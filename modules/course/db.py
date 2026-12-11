# ==========================================================
# modules/course/db.py
# 功能：排課模組自己的資料表與測試資料（空殼，由負責的組員填入內容）
#
# 約定：
#   - 資料表名稱加上前綴 course_，例如 course_xxx
#   - 共用資料表 users、spaces 由 core/database.py 建立，這裡只能用外鍵參照，不要修改
#   - main.py 啟動時會依序呼叫 create_tables()、insert_test_data()
#     （一定在共用資料表建立之後才呼叫）
#
# 範例：
#   from core.database import get_connection
#
#   def create_tables():
#       with get_connection() as conn:
#           conn.execute("""
#               CREATE TABLE IF NOT EXISTS course_example (
#                   id      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
#                   user_id INTEGER NOT NULL REFERENCES users(id)
#               )
#           """)
# ==========================================================


from core.database import get_connection


def create_tables():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS course_courses (
                id SERIAL PRIMARY KEY,
                course_name TEXT NOT NULL,
                teacher_id INTEGER NOT NULL REFERENCES users(id),
                description TEXT,
                created_at TIMESTAMP(0) DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS course_schedules (
                id SERIAL PRIMARY KEY,
                course_id INTEGER NOT NULL REFERENCES course_courses(id) ON DELETE CASCADE,
                space_id INTEGER NOT NULL REFERENCES spaces(id),
                schedule_type TEXT NOT NULL CHECK (schedule_type IN ('single', 'weekly')),
                usage_date DATE,
                start_date DATE,
                end_date DATE,
                weekday INTEGER CHECK (weekday BETWEEN 1 AND 7),
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved')),
                created_by INTEGER REFERENCES users(id),
                created_at TIMESTAMP(0) DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS course_schedule_exceptions (
                id SERIAL PRIMARY KEY,
                schedule_id INTEGER NOT NULL REFERENCES course_schedules(id) ON DELETE CASCADE,
                original_date DATE NOT NULL,
                action TEXT NOT NULL CHECK (action IN ('cancel', 'move')),
                new_date DATE,
                new_space_id INTEGER REFERENCES spaces(id),
                new_start_time TEXT,
                new_end_time TEXT,
                created_at TIMESTAMP(0) DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS course_delegated_requests (
                id SERIAL PRIMARY KEY,
                requested_by_user_id INTEGER NOT NULL REFERENCES users(id),
                teacher_id INTEGER NOT NULL REFERENCES users(id),
                course_name TEXT NOT NULL,
                purpose TEXT NOT NULL,
                schedule_type TEXT NOT NULL DEFAULT 'single' CHECK (schedule_type IN ('single', 'weekly')),
                space_id INTEGER REFERENCES spaces(id),
                usage_date DATE,
                start_date DATE,
                end_date DATE,
                weekday INTEGER CHECK (weekday BETWEEN 1 AND 7),
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'confirmed', 'rejected')),
                handled_by INTEGER REFERENCES users(id),
                created_at TIMESTAMP(0) DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.commit()


def insert_test_data():
    with get_connection() as conn:
        existing_courses = conn.execute("SELECT COUNT(*) AS cnt FROM course_courses").fetchone()
        cnt = existing_courses["cnt"] if isinstance(existing_courses, dict) else existing_courses[0]
        if cnt > 0:
            return

        teacher_row = conn.execute("SELECT id FROM users WHERE username = 'teacher1'").fetchone()
        if not teacher_row:
            teacher_row = conn.execute("SELECT id FROM users WHERE role = 'teacher' LIMIT 1").fetchone()
        if not teacher_row:
            return
        teacher_id = teacher_row["id"] if isinstance(teacher_row, dict) else teacher_row[0]

        space_row = conn.execute("SELECT id FROM spaces WHERE code = '203'").fetchone()
        if not space_row:
            space_row = conn.execute("SELECT id FROM spaces LIMIT 1").fetchone()
        if not space_row:
            return
        space_id = space_row["id"] if isinstance(space_row, dict) else space_row[0]

        course_row = conn.execute(
            """
            INSERT INTO course_courses (course_name, teacher_id, description)
            VALUES (%s, %s, %s)
            RETURNING id
            """,
            ("軟體工程", teacher_id, "排課測試課程"),
        ).fetchone()
        course_id = course_row["id"] if isinstance(course_row, dict) else course_row[0]

        conn.execute(
            """
            INSERT INTO course_schedules (
                course_id, space_id, schedule_type, usage_date,
                start_time, end_time, status, created_by
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (course_id, space_id, "single", "2026-12-08", "09:10", "12:00", "pending", teacher_id),
        )
        conn.commit()