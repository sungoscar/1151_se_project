"""Public Space queries and transactional administrator APIs."""
from contextlib import contextmanager
import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import ValidationError
from core.auth import check_role
from core.space_policy import is_department_space
from core.database import get_connection
from modules.space.models import Active, Classroom, Floor, Media
from modules.space.db import demo_mode
from modules.space.official import photo_rows


class SpaceRoute(APIRoute):
    def get_route_handler(self):
        original = super().get_route_handler()

        async def handler(request):
            try:
                return await original(request)
            except RequestValidationError:
                raise HTTPException(400, '參數格式錯誤，請檢查 ID、容量及查詢條件') from None
        return handler


router = APIRouter(prefix='/api/space', tags=['空間查詢模組'], route_class=SpaceRoute)


@contextmanager
def database():
    try:
        with get_connection() as conn:
            yield conn
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, '教室編號、樓層名稱或媒體資源已存在') from None
    except psycopg.errors.ForeignKeyViolation:
        raise HTTPException(409, '資料仍被引用，或指定樓層已不存在；請重新整理或改為停用') from None
    except (psycopg.errors.CheckViolation, psycopg.errors.NotNullViolation, psycopg.DataError):
        raise HTTPException(400, '資料內容不符合規則') from None
    except (psycopg.Error, RuntimeError):
        # Core RuntimeError contains credentials; do not log/return its message.
        raise HTTPException(503, '資料庫暫時無法完成操作，請稍後重試') from None


def administrator(request: Request):
    user = check_role(request, 'admin')
    origin = request.headers.get('origin')
    if (origin and origin != str(request.base_url).rstrip('/')) or request.headers.get('sec-fetch-site') == 'cross-site':
        raise HTTPException(403, '不允許跨站管理操作')
    with database() as conn:
        current = conn.execute('SELECT role, status FROM users WHERE id = %s', (user['id'],)).fetchone()
    if not current or current['role'] != 'admin' or current['status'] != 'active':
        raise HTTPException(403, '管理員權限已失效，請重新登入')
    return user


def form(model):
    async def parse(request: Request, _=Depends(administrator)):
        try:
            data = model.model_validate(dict(await request.form()))
            if getattr(data, 'is_demo', False) and not demo_mode():
                raise HTTPException(400, '示範資料僅限隔離測試模式')
            return data
        except ValidationError as error:
            first = error.errors(include_input=False)[0]
            field = '.'.join(str(part) for part in first['loc'])
            raise HTTPException(400, f"欄位 {field or '資料'} 有誤：{first['msg']}") from None
    return parse


CAPACITY = 'CASE WHEN COALESCE(d.capacity_verified, TRUE) THEN COALESCE(d.catalog_capacity,s.capacity) END'
NAME = 'COALESCE(d.catalog_name,s.name)'
VISIBLE = '(NOT COALESCE(d.is_demo,FALSE) AND NOT COALESCE(f.is_demo,FALSE))'
BOOKABLE = '(COALESCE(d.is_bookable,FALSE) AND COALESCE(d.is_active,TRUE) AND NOT COALESCE(d.is_demo,FALSE))'
COLUMNS = f"""
    SELECT s.id, s.code, {NAME} AS name, {CAPACITY} AS capacity, d.floor_id, f.name AS floor,
           COALESCE(d.description, '') AS description, COALESCE(d.equipment, '') AS equipment,
           COALESCE(d.space_type,'') AS space_type, {BOOKABLE} AS is_bookable,
           COALESCE(d.is_bookable,FALSE) AS booking_approved,
           COALESCE(d.booking_source,'') AS booking_source,
           c.code IS NOT NULL AS is_official, c.entry->'supplemental' AS supplemental,
           COALESCE(d.source, '') AS source, COALESCE(d.is_demo, FALSE) AS is_demo,
           COALESCE(d.is_active, TRUE) AS is_active, d.marker_x, d.marker_y,
           (SELECT url FROM space_images WHERE space_id=s.id AND kind='photo' AND (%s OR NOT is_demo) ORDER BY id LIMIT 1) AS photo_url,
           (SELECT is_demo FROM space_images WHERE space_id=s.id AND kind='photo' AND (%s OR NOT is_demo) ORDER BY id LIMIT 1) AS photo_is_demo
    FROM spaces s LEFT JOIN space_details d ON d.space_id=s.id
    LEFT JOIN space_floors f ON f.id=d.floor_id
    LEFT JOIN space_catalog c ON c.code=s.code
"""


def require_space(conn, space_id):
    if conn.execute('SELECT id FROM spaces WHERE id=%s FOR UPDATE', (space_id,)).fetchone() is None:
        raise HTTPException(404, '找不到教室')


def room_access(room):
    # Catalog approval is a separate record from the modules' selection rules.
    enabled = room.get('id') is not None and room['is_active'] and not room['is_demo']
    room['can_book'] = enabled and is_department_space(room['code'])
    room['can_schedule'] = enabled
    return room


def get_space(conn, space_id):
    demo = demo_mode()
    row = conn.execute(COLUMNS + f' WHERE s.id=%s AND (%s OR {VISIBLE})',
                       (demo, demo, space_id, demo)).fetchone()
    if row is None:
        raise HTTPException(404, '找不到教室')
    row['images'] = conn.execute('SELECT * FROM space_images WHERE space_id=%s AND (%s OR NOT is_demo) ORDER BY id', (space_id, demo)).fetchall()
    row['floor_plan'] = (conn.execute('SELECT * FROM space_floors WHERE id=%s', (row['floor_id'],)).fetchone()
                         if row['floor_id'] else None)
    return room_access(row)


def save_details(conn, space_id, data):
    conn.execute("""
        INSERT INTO space_details(space_id, floor_id, description, equipment, source,
                                  is_demo, is_active, marker_x, marker_y,space_type,is_bookable,
                                  booking_source,capacity_verified)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT (space_id) DO UPDATE SET floor_id=EXCLUDED.floor_id,
            description=EXCLUDED.description, equipment=EXCLUDED.equipment, source=EXCLUDED.source,
            is_demo=EXCLUDED.is_demo, is_active=EXCLUDED.is_active,
            marker_x=EXCLUDED.marker_x, marker_y=EXCLUDED.marker_y, space_type=EXCLUDED.space_type,
            is_bookable=EXCLUDED.is_bookable, booking_source=EXCLUDED.booking_source,
            capacity_verified=EXCLUDED.capacity_verified,catalog_name=NULL,catalog_capacity=NULL
    """, (space_id, data.floor_id, data.description, data.equipment, data.source,
          data.is_demo, data.is_active, data.marker_x, data.marker_y, data.space_type,
          data.is_bookable, data.booking_source, data.capacity is not None))


@router.get('/classrooms')
def classrooms(q: str = Query('', max_length=200), floor_id: int | None = Query(None, gt=0),
               min_capacity: int | None = Query(None, gt=0), max_capacity: int | None = Query(None, gt=0),
               active_only: bool = True, bookable_only: bool = False,
               space_type: str = Query('', max_length=80), include_directory: bool = False):
    if min_capacity and max_capacity and min_capacity > max_capacity:
        raise HTTPException(400, '最小容量不可大於最大容量')
    demo = demo_mode()
    clauses, params = [f'(%s OR {VISIBLE})'], [demo, demo, demo]
    if active_only:
        clauses.append('COALESCE(d.is_active, TRUE)')
    if bookable_only:
        clauses.append(BOOKABLE)
    if q.strip():
        needle = q.strip()
        clauses.append(f'(strpos(lower(s.code), lower(%s)) > 0 OR strpos(lower({NAME}), lower(%s)) > 0)')
        params.extend([needle.removeprefix('管') or needle, needle])
    for value, clause in ((floor_id, 'd.floor_id=%s'), (min_capacity, f'({CAPACITY}) >= %s'),
                          (max_capacity, f'({CAPACITY}) <= %s'), (space_type or None,'d.space_type=%s')):
        if value is not None:
            clauses.append(clause)
            params.append(value)
    with database() as conn:
        rows = conn.execute(COLUMNS + ' WHERE ' + ' AND '.join(clauses) + ' ORDER BY s.code, s.id', params).fetchall()
        if include_directory and not (bookable_only or min_capacity or max_capacity):
            rows.extend(row for row in directory(conn, floor_id, q.strip(), space_type)
                        if row['is_active'] or not active_only)
            rows.sort(key=lambda row: row['code'])
    return {'data': [room_access(room) for room in rows]}


def directory(conn, floor_id=None, query='', space_type='', code=None):
    rows = conn.execute("""
        SELECT c.entry,c.floor_id FROM space_catalog c
        WHERE NOT EXISTS (SELECT 1 FROM spaces s WHERE s.code=c.code)
          AND (%s::integer IS NULL OR c.floor_id=%s)
          AND (%s='' OR c.entry->>'space_type'=%s)
          AND (%s::text IS NULL OR c.code=%s)
        ORDER BY c.code
    """, (floor_id, floor_id, space_type, space_type, code, code)).fetchall()
    entries = []
    for row in rows:
        entry = row['entry']
        if query and query.casefold() not in entry['name'].casefold() and (
                (query.removeprefix('管') or query).casefold() not in entry['code'].casefold()):
            continue
        photos = list(photo_rows(entry))
        entries.append(dict(entry, id=None, floor_id=row['floor_id'], is_active=entry.get('is_active', True),
                            is_official=True, is_bookable=False, is_demo=False,
                            images=photos, photo_url=photos[0]['url'] if photos else None))
    return entries


@router.get('/directory/{code}')
def directory_entry(code: str):
    with database() as conn:
        item = directory(conn, code=code)
        if not item:
            linked = conn.execute('SELECT id FROM spaces WHERE code=%s', (code,)).fetchone()
            if linked:
                return {'data': get_space(conn, linked['id'])}
            raise HTTPException(404, '找不到官方空間')
        row = item[0]
        row['floor_plan'] = conn.execute('SELECT * FROM space_floors WHERE id=%s', (row['floor_id'],)).fetchone()
        return {'data': room_access(row)}


@router.patch('/directory/{code}')
def update_directory_entry(code: str, data: Classroom = Depends(form(Classroom))):
    """Maintain a directory-only space without writing an unknown capacity to Core."""
    with database() as conn:
        row = conn.execute('SELECT * FROM space_catalog WHERE code=%s FOR UPDATE', (code,)).fetchone()
        if not row or 'count' in row['entry']:
            raise HTTPException(404, '找不到可維護的個別空間')
        if conn.execute('SELECT 1 FROM spaces WHERE code=%s', (code,)).fetchone():
            raise HTTPException(409, '此空間已有共用 ID，請重新整理後編輯')
        entry = row['entry']
        if (data.code, data.name, data.floor_id, data.space_type) != (
                code, entry['name'], row['floor_id'], entry['space_type']):
            raise HTTPException(400, '尚未連結的資料須保留官方編號、名稱、樓層與分類')
        if data.capacity is not None or data.is_bookable or data.is_demo:
            raise HTTPException(400, '請透過新增共用空間登錄已確認的容量')
        entry.update(description=data.description, equipment=data.equipment,
                     marker_x=data.marker_x, marker_y=data.marker_y, is_active=data.is_active)
        conn.execute('UPDATE space_catalog SET entry=%s WHERE code=%s', (Jsonb(entry), code))
        return {'data': directory(conn, code=code)[0]}


@router.get('/floors')
def floors():
    with database() as conn:
        return {'data': conn.execute('SELECT * FROM space_floors WHERE (%s OR NOT is_demo) ORDER BY sort_order, name, id', (demo_mode(),)).fetchall()}


@router.get('/floors/{floor_id}')
def floor_plan(floor_id: int):
    with database() as conn:
        demo = demo_mode()
        row = conn.execute('SELECT * FROM space_floors WHERE id=%s AND (%s OR NOT is_demo)', (floor_id,demo)).fetchone()
        if row is None:
            raise HTTPException(404, '找不到樓層')
        row['markers'] = conn.execute(COLUMNS + f' WHERE d.floor_id=%s AND (d.is_active OR c.code IS NOT NULL) AND d.marker_x IS NOT NULL AND (%s OR {VISIBLE}) ORDER BY s.code',
                                      (demo,demo,floor_id,demo)).fetchall()
        entries = directory(conn, floor_id)
        row['markers'].extend(item for item in entries if item.get('marker_x') is not None)
        for marker in row['markers']:
            room_access(marker)
        row['groups'] = [item for item in entries if item.get('count')]
        return {'data': row}


@router.get('/classrooms/{space_id}')
def classroom(space_id: int):
    with database() as conn:
        return {'data': get_space(conn, space_id)}


@router.get('/classrooms/{space_id}/images')
def images(space_id: int):
    with database() as conn:
        return {'data': get_space(conn, space_id)['images']}


@router.post('/classrooms', status_code=201)
def create_classroom(data: Classroom = Depends(form(Classroom))):
    if data.capacity is None:
        raise HTTPException(400, '新增共用空間須填寫已確認的容量')
    with database() as conn:
        row = conn.execute('INSERT INTO spaces(code, name, capacity) VALUES (%s,%s,%s) RETURNING id',
                           (data.code, data.name, data.capacity)).fetchone()
        save_details(conn, row['id'], data)
        catalog = conn.execute('SELECT entry FROM space_catalog WHERE code=%s', (data.code,)).fetchone()
        if catalog:
            if 'count' in catalog['entry']:
                raise HTTPException(400, '官方群組沒有個別借用空間')
            for photo in photo_rows(catalog['entry']):
                conn.execute("INSERT INTO space_images(space_id,kind,url,caption,source) VALUES (%s,'photo',%s,%s,%s) ON CONFLICT DO NOTHING",
                             (row['id'], photo['url'], photo['caption'], photo['source']))
        return {'data': get_space(conn, row['id'])}


@router.put('/classrooms/{space_id}')
def update_classroom(space_id: int, data: Classroom = Depends(form(Classroom))):
    with database() as conn:
        require_space(conn, space_id)
        current = get_space(conn, space_id)
        if current['is_official'] and (data.code != current['code'] or data.is_demo):
            raise HTTPException(409, '官方空間編號不得變更或標示為測試資料')
        shared = conn.execute('SELECT name,capacity FROM spaces WHERE id=%s', (space_id,)).fetchone()
        name_conflict = current['is_official'] and shared['name'] != current['name']
        capacity_conflict = current['is_official'] and current['capacity'] is not None and shared['capacity'] != current['capacity']
        preserve_name = name_conflict and data.name == current['name']
        preserve_capacity = capacity_conflict and data.capacity == current['capacity']
        conn.execute('UPDATE spaces SET code=%s, name=%s, capacity=COALESCE(%s,capacity) WHERE id=%s',
                     (data.code, shared['name'] if preserve_name else data.name,
                      None if preserve_capacity else data.capacity, space_id))
        save_details(conn, space_id, data)
        if preserve_name or preserve_capacity:
            conn.execute('UPDATE space_details SET catalog_name=%s,catalog_capacity=%s WHERE space_id=%s',
                         (data.name if preserve_name else None, data.capacity if preserve_capacity else None, space_id))
        return {'data': get_space(conn, space_id)}


@router.patch('/classrooms/{space_id}/active')
def set_active(space_id: int, data: Active = Depends(form(Active))):
    with database() as conn:
        require_space(conn, space_id)
        conn.execute('INSERT INTO space_details(space_id,is_active) VALUES (%s,%s) '
                     'ON CONFLICT(space_id) DO UPDATE SET is_active=EXCLUDED.is_active', (space_id, data.is_active))
        return {'data': get_space(conn, space_id)}


def has_external_references(conn, space_id):
    """Check even CASCADE/SET NULL FKs. Parent row lock blocks racing FK inserts."""
    references = conn.execute("""
        SELECT ns.nspname AS schema_name, t.relname AS table_name,
               array_agg(a.attname ORDER BY keys.ord) AS child_columns,
               array_agg(p.attname ORDER BY keys.ord) AS parent_columns
        FROM pg_constraint c
        JOIN pg_class t ON t.oid=c.conrelid
        JOIN pg_namespace ns ON ns.oid=t.relnamespace
        CROSS JOIN LATERAL unnest(c.conkey, c.confkey) WITH ORDINALITY keys(child, parent, ord)
        JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=keys.child
        JOIN pg_attribute p ON p.attrelid=c.confrelid AND p.attnum=keys.parent
        WHERE c.contype='f' AND c.confrelid='spaces'::regclass
          AND c.conrelid NOT IN ('space_details'::regclass, 'space_images'::regclass)
        GROUP BY c.oid, ns.nspname, t.relname
    """).fetchall()
    for ref in references:
        joins = sql.SQL(' AND ').join(sql.SQL('child.{} = parent.{}').format(sql.Identifier(a), sql.Identifier(b))
                                     for a, b in zip(ref['child_columns'], ref['parent_columns']))
        query = sql.SQL('SELECT EXISTS(SELECT 1 FROM {}.{} child JOIN spaces parent ON {} WHERE parent.id=%s) AS used').format(
            sql.Identifier(ref['schema_name']), sql.Identifier(ref['table_name']), joins)
        if conn.execute(query, (space_id,)).fetchone()['used']:
            return True
    return False


@router.delete('/classrooms/{space_id}', dependencies=[Depends(administrator)])
def delete_classroom(space_id: int):
    with database() as conn:
        require_space(conn, space_id)
        if conn.execute('SELECT 1 FROM spaces JOIN space_catalog USING(code) WHERE spaces.id=%s', (space_id,)).fetchone():
            raise HTTPException(409, '官方空間請使用停用，以保留官方清單與共用 ID')
        if has_external_references(conn, space_id):
            raise HTTPException(409, '教室已有其他模組引用，請改為停用；歷史資料將保留')
        conn.execute('DELETE FROM spaces WHERE id=%s', (space_id,))
    return {'data': {'id': space_id, 'deleted': True}}


@router.post('/floors', status_code=201)
def create_floor(data: Floor = Depends(form(Floor))):
    with database() as conn:
        row = conn.execute('INSERT INTO space_floors(name,sort_order,plan_url,source,is_demo) VALUES (%s,%s,%s,%s,%s) RETURNING *',
                           (data.name, data.sort_order, data.plan_url, data.source, data.is_demo)).fetchone()
        return {'data': row}


@router.put('/floors/{floor_id}')
def update_floor(floor_id: int, data: Floor = Depends(form(Floor))):
    with database() as conn:
        row = conn.execute('UPDATE space_floors SET name=%s,sort_order=%s,plan_url=%s,source=%s,is_demo=%s WHERE id=%s RETURNING *',
                           (data.name, data.sort_order, data.plan_url, data.source, data.is_demo, floor_id)).fetchone()
        if not row:
            raise HTTPException(404, '找不到樓層')
        return {'data': row}


@router.post('/classrooms/{space_id}/images', status_code=201)
def create_image(space_id: int, data: Media = Depends(form(Media))):
    with database() as conn:
        require_space(conn, space_id)
        row = conn.execute('INSERT INTO space_images(space_id,kind,url,caption,source,is_demo) VALUES (%s,%s,%s,%s,%s,%s) RETURNING *',
                           (space_id, data.kind, data.url, data.caption, data.source, data.is_demo)).fetchone()
        return {'data': row}


@router.put('/classrooms/{space_id}/images/{image_id}')
def update_image(space_id: int, image_id: int, data: Media = Depends(form(Media))):
    with database() as conn:
        require_space(conn, space_id)
        row = conn.execute('UPDATE space_images SET kind=%s,url=%s,caption=%s,source=%s,is_demo=%s WHERE id=%s AND space_id=%s RETURNING *',
                           (data.kind, data.url, data.caption, data.source, data.is_demo, image_id, space_id)).fetchone()
        if not row:
            raise HTTPException(404, '找不到此教室的媒體資源')
        return {'data': row}


@router.delete('/classrooms/{space_id}/images/{image_id}', dependencies=[Depends(administrator)])
def delete_image(space_id: int, image_id: int):
    with database() as conn:
        require_space(conn, space_id)
        row = conn.execute('DELETE FROM space_images WHERE id=%s AND space_id=%s RETURNING id', (image_id, space_id)).fetchone()
        if not row:
            raise HTTPException(404, '找不到此教室的媒體資源')
        return {'data': {'id': image_id, 'deleted': True}}
