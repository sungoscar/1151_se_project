"""Space schema and startup data."""
import os
from core.database import get_connection
from modules.space.official import install_catalog, create_catalog_tables


def demo_mode():
    return os.environ.get('SPACE_TEST_MODE') == '1'


def create_tables():
    """Additive and idempotent; shared tables remain owned by Core."""
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS space_floors (
                id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                sort_order INTEGER NOT NULL DEFAULT 0,
                plan_url TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT '',
                is_demo BOOLEAN NOT NULL DEFAULT FALSE
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS space_details (
                space_id INTEGER PRIMARY KEY REFERENCES spaces(id) ON DELETE CASCADE,
                floor_id INTEGER REFERENCES space_floors(id) ON DELETE RESTRICT,
                description TEXT NOT NULL DEFAULT '',
                equipment TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT '',
                is_demo BOOLEAN NOT NULL DEFAULT FALSE,
                is_active BOOLEAN NOT NULL DEFAULT TRUE,
                marker_x DOUBLE PRECISION,
                marker_y DOUBLE PRECISION,
                CHECK ((marker_x IS NULL AND marker_y IS NULL) OR
                       (floor_id IS NOT NULL AND marker_x IS NOT NULL AND marker_y IS NOT NULL
                        AND marker_x BETWEEN 0 AND 100 AND marker_y BETWEEN 0 AND 100))
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS space_images (
                id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                space_id INTEGER NOT NULL REFERENCES spaces(id) ON DELETE CASCADE,
                kind TEXT NOT NULL CHECK (kind IN ('photo', 'panorama')),
                url TEXT NOT NULL,
                caption TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT '',
                is_demo BOOLEAN NOT NULL DEFAULT FALSE,
                UNIQUE (space_id, kind, url)
            )
        """)
        conn.execute('CREATE INDEX IF NOT EXISTS space_details_floor_idx ON space_details(floor_id)')
        create_catalog_tables(conn)


def insert_test_data():
    """The existing main.py hook installs the official edition by default."""
    if not demo_mode():
        with get_connection() as conn:
            install_catalog(conn)
        return
    with get_connection() as conn:
        for floor in ('示意 2F', '示意 4F'):
            conn.execute("""
                INSERT INTO space_floors(name, plan_url, source, is_demo)
                VALUES (%s, '/space/assets/demo-plan.svg', '本專案自製示意圖，非真實管院配置', TRUE)
                ON CONFLICT (name) DO NOTHING
            """, (floor,))
        for code, capacity, floor, x in (
            ('203', 40, '示意 2F', 25), ('204', 40, '示意 2F', 75),
            ('441', 10, '示意 4F', 25), ('443', 12, '示意 4F', 75),
        ):
            row = conn.execute("""
                INSERT INTO space_details(space_id, floor_id, description, source,
                                          is_demo, marker_x, marker_y)
                SELECT s.id, f.id, '公版測試資料；容量、樓層及位置待管理員查證。',
                       'README 第 14.5 節公版測試資料；非正式教室清冊', TRUE, %s, 40
                FROM spaces s CROSS JOIN space_floors f
                WHERE s.code = %s AND s.name = %s AND s.capacity = %s AND f.name = %s
                ON CONFLICT (space_id) DO NOTHING RETURNING space_id
            """, (x, code, f'{code} 教室', capacity, floor)).fetchone()
            if row:
                for kind, url, caption in (
                    ('photo', '/space/assets/demo-plan.svg', '示意素材，非教室實景照片'),
                    ('panorama', '/space/assets/demo-panorama.png', '360° 測試網格，非管院實景'),
                ):
                    conn.execute("""
                        INSERT INTO space_images(space_id, kind, url, caption, source, is_demo)
                        VALUES (%s, %s, %s, %s, '本專案程式繪製，可自由使用', TRUE)
                        ON CONFLICT DO NOTHING
                    """, (row['space_id'], kind, url, caption))
