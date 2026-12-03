"""Install a reviewed snapshot of the college's public space directory."""
import json
from pathlib import Path
from psycopg.types.json import Jsonb


def snapshot():
    return json.loads(Path(__file__).with_name('official_catalog.json').read_text(encoding='utf-8'))


def create_catalog_tables(conn):
    conn.execute("""
        ALTER TABLE space_details
            ADD COLUMN IF NOT EXISTS space_type TEXT NOT NULL DEFAULT '',
            ADD COLUMN IF NOT EXISTS is_bookable BOOLEAN NOT NULL DEFAULT FALSE,
            ADD COLUMN IF NOT EXISTS booking_source TEXT NOT NULL DEFAULT '',
            ADD COLUMN IF NOT EXISTS capacity_verified BOOLEAN NOT NULL DEFAULT TRUE,
            ADD COLUMN IF NOT EXISTS catalog_name TEXT,
            ADD COLUMN IF NOT EXISTS catalog_capacity INTEGER
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS space_catalog (
            code TEXT PRIMARY KEY,
            floor_id INTEGER NOT NULL REFERENCES space_floors(id),
            entry JSONB NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS space_catalog_imports (
            edition TEXT PRIMARY KEY,
            report JSONB NOT NULL
        )
    """)


def photo_rows(entry):
    seen = set()
    for item in entry.get('supplemental', []):
        for url in item['photos']:
            if url not in seen:
                seen.add(url)
                yield {'kind': 'photo', 'url': url, 'source': item['url'],
                       'caption': '官方空間照片', 'is_demo': False}


def retire_broken_seed_photos(conn, catalog):
    """Retain known broken source links in the audit data, outside the gallery."""
    for room in catalog['rooms']:
        sources = room.get('supplemental', [])
        if not any(item.get('unavailable_photos') for item in sources):
            continue
        conn.execute("""
            UPDATE space_catalog SET entry=jsonb_set(entry,'{supplemental}',%s)
            WHERE code=%s AND entry->'supplemental' IS DISTINCT FROM %s
        """, (Jsonb(sources), room['code'], Jsonb(sources)))
        for item in sources:
            for url in item.get('unavailable_photos', []):
                conn.execute("""
                    DELETE FROM space_images i USING spaces s
                    WHERE i.space_id=s.id AND s.code=%s AND i.kind='photo'
                      AND i.url=%s AND i.source=%s AND i.caption='官方空間照片' AND NOT i.is_demo
                """, (room['code'], url, item['url']))


def install_catalog(conn):
    from modules.space.router import has_external_references

    data = snapshot()
    edition = data['updated']
    # Serialize initial installs so multiple workers do not overwrite later admin edits.
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('space-official-catalog'))")
    previous = conn.execute('SELECT report FROM space_catalog_imports WHERE edition=%s', (edition,)).fetchone()
    if previous:
        retire_broken_seed_photos(conn, data)
        return previous['report']
    report = dict(inserted=0, matched=0, directory_only=0, retained_conflicts=[], existing_ids={})
    floors = {}
    for order, floor in enumerate(data['floors']):
        row = conn.execute("""
            INSERT INTO space_floors(name, sort_order, plan_url, source, is_demo)
            VALUES (%s,%s,%s,%s,FALSE)
            ON CONFLICT(name) DO UPDATE SET sort_order=EXCLUDED.sort_order,
                plan_url=EXCLUDED.plan_url, source=EXCLUDED.source, is_demo=FALSE
            RETURNING id
        """, (floor['name'], order, floor['plan_url'], data['source'] + '#floor-' + floor['name'])).fetchone()
        floors[floor['name']] = row['id']

    for entry in [*data['rooms'], data['group']]:
        code, name, floor = entry['code'], entry['name'], entry['floor']
        capacity = entry.get('capacity')
        details = dict(entry, source=data['source'] + '#floor-' + floor)
        conn.execute("""
            INSERT INTO space_catalog(code, floor_id, entry) VALUES (%s,%s,%s)
            ON CONFLICT(code) DO UPDATE SET floor_id=EXCLUDED.floor_id, entry=EXCLUDED.entry
        """, (code, floors[floor], Jsonb(details)))
        if 'count' in entry:
            continue
        row = conn.execute('SELECT * FROM spaces WHERE code=%s FOR UPDATE', (code,)).fetchone()
        if row:
            report['matched'] += 1
            report['existing_ids'][code] = row['id']
            # Catalog display remains official even when shared history needs review.
            differs = row['name'] != name or row['capacity'] != capacity
            if differs and has_external_references(conn, row['id']):
                report['retained_conflicts'].append({'code': code, 'id': row['id'],
                    'shared_name': row['name'], 'shared_capacity': row['capacity'],
                    'official_name': name, 'official_capacity': capacity})
            else:
                conn.execute('UPDATE spaces SET name=%s, capacity=COALESCE(%s, capacity) WHERE id=%s',
                             (name, capacity, row['id']))
        elif capacity is not None:
            row = conn.execute('INSERT INTO spaces(code,name,capacity) VALUES (%s,%s,%s) RETURNING id',
                               (code, name, capacity)).fetchone()
            report['inserted'] += 1
        else:
            report['directory_only'] += 1
            continue

        equipment = entry.get('equipment', '')
        conn.execute("""
            INSERT INTO space_details(space_id,floor_id,space_type,source,equipment,capacity_verified,
                                      catalog_name,catalog_capacity,marker_x,marker_y)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT(space_id) DO UPDATE SET floor_id=EXCLUDED.floor_id,
                space_type=EXCLUDED.space_type, source=EXCLUDED.source, is_demo=FALSE,
                description=CASE WHEN space_details.is_demo THEN '' ELSE space_details.description END,
                equipment=CASE WHEN EXCLUDED.equipment<>'' OR space_details.is_demo
                    THEN EXCLUDED.equipment ELSE space_details.equipment END,
                capacity_verified=EXCLUDED.capacity_verified,
                catalog_name=EXCLUDED.catalog_name,catalog_capacity=EXCLUDED.catalog_capacity,
                marker_x=EXCLUDED.marker_x,marker_y=EXCLUDED.marker_y
        """, (row['id'], floors[floor], entry['space_type'], details['source'], equipment,
              capacity is not None, name, capacity, entry['marker_x'], entry['marker_y']))
        for image in photo_rows(entry):
            conn.execute("""
                INSERT INTO space_images(space_id,kind,url,caption,source)
                VALUES (%s,'photo',%s,%s,%s) ON CONFLICT DO NOTHING
            """, (row['id'], image['url'], image['caption'], image['source']))

    conn.execute('INSERT INTO space_catalog_imports VALUES (%s,%s)', (edition, Jsonb(report)))
    return report
