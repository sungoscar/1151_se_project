"""unittest + real PostgreSQL, entirely isolated in a rolled-back schema.

Uses existing dependencies only. No DROP, reset, persistent fixtures or changes
to public tables. SPACE_TEST_DATABASE_URL optionally overrides the local config.
"""
from contextlib import contextmanager
from datetime import timedelta
import importlib
import os
import threading
import unittest
from unittest.mock import patch
import uuid

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from fastapi.testclient import TestClient
from pydantic import ValidationError
from core.config import DATABASE_URL
from modules.space.models import Classroom, Floor, Media


class ValidationTests(unittest.TestCase):
    def test_bad_capacity_and_marker(self):
        for fields in ({'capacity': 0}, {'capacity': -1}, {'capacity': 'abc'}, {'marker_x': 20},
                       {'marker_x': 20, 'marker_y': 30}, {'floor_id': 1, 'marker_x': 'nan', 'marker_y': 20},
                       {'floor_id': 1, 'marker_x': 101, 'marker_y': 20}, {'code': '  '}):
            with self.subTest(fields=fields), self.assertRaises(ValidationError):
                Classroom.model_validate({'code': 'A', 'name': 'A', 'capacity': 10} | fields)

    def test_media_urls(self):
        for url in ('javascript:alert(1)', '//evil.example/a.jpg', '/common/login.html',
                    '/space/assets/../x', '/space/assets/%2e%2e/x', 'https://u:p@example.com/a',
                    'https://example.com/\\x', 'data:image/svg+xml,x'):
            with self.subTest(url=url), self.assertRaises(ValidationError):
                Media(kind='photo', url=url)
        self.assertEqual(Media(kind='panorama', url='/space/assets/demo-panorama.png').kind, 'panorama')
        self.assertEqual(Floor(name='1F', plan_url='').plan_url, '')


class PostgreSQLSpaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.conn = psycopg.connect(os.environ.get('SPACE_TEST_DATABASE_URL', DATABASE_URL),
                                      row_factory=dict_row, connect_timeout=5)
        except psycopg.Error:
            raise unittest.SkipTest('PostgreSQL unavailable; integration tests NOT verified') from None
        cls.schema = 'space_test_' + uuid.uuid4().hex
        cls.conn.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(cls.schema)))
        cls.conn.execute(sql.SQL('SET LOCAL search_path TO {}').format(sql.Identifier(cls.schema)))
        lock = threading.RLock()

        @contextmanager
        def connection():
            with lock:
                with cls.conn.transaction():
                    yield cls.conn

        cls.patches = []
        try:
            if os.environ.get('SPACE_BROWSER_OFFICIAL') != '1':
                test_mode = patch.dict(os.environ, {'SPACE_TEST_MODE': '1'})
                test_mode.start()
                cls.patches.append(test_mode)
            # Core creates its own fixtures only in this isolated schema. Main's
            # real initialization and original Session/auth routes are exercised.
            for target in ('core.database.get_connection', 'modules.space.db.get_connection',
                           'modules.space.router.get_connection', 'core.router.get_connection',
                           'modules.booking.db.get_connection', 'modules.booking.router.get_connection',
                           'modules.course.db.get_connection', 'modules.course.router.get_connection'):
                p = patch(target, connection)
                p.start()
                cls.patches.append(p)
            cls.app = importlib.import_module('main').app
        except BaseException:
            cls.cleanup()
            raise

    @classmethod
    def cleanup(cls):
        for p in reversed(cls.patches):
            p.stop()
        cls.conn.rollback()  # removes the entire uncommitted test schema
        cls.conn.close()

    @classmethod
    def tearDownClass(cls):
        cls.cleanup()

    def setUp(self):
        self.transaction = self.conn.transaction(force_rollback=True)
        self.transaction.__enter__()
        self.client = TestClient(self.app)

    def tearDown(self):
        self.client.close()
        self.transaction.__exit__(None, None, None)

    def login(self, username='admin'):
        response = self.client.post('/api/auth/login', data={'username': username, 'password': '1234'})
        self.assertEqual(response.status_code, 200, response.text)

    def create(self, **fields):
        self.login()
        response = self.client.post('/api/space/classrooms', data={'code': 'TEST-A', 'name': '測試教室', 'capacity': 30} | fields)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()['data']

    def test_room_schedule_and_booking_rules(self):
        from modules.course.router import _today
        self.login()
        rooms = {r['code']: r['id'] for r in self.client.get('/api/space/classrooms').json()['data']}
        self.conn.execute("UPDATE space_details SET is_demo=false WHERE space_id=ANY(%s)",
                          ([rooms['203'], rooms['204'], rooms['443']],))
        day = _today() + timedelta(days=30)
        path = '/api/course/schedules'
        data = dict(course_id=1, space_id=rooms['203'], usage_date=str(day), schedule_type='single',
                    start_time='10:00', end_time='11:00', status='approved')

        def submit(expected, **updates):
            res = self.client.post(path, data=data | updates)
            self.assertEqual(res.status_code, expected, res.text)
            return res.json().get('schedule')

        submit(400, usage_date=str(_today() - timedelta(days=1)))
        submit(400, schedule_type='weekly', start_date=str(day), end_date=str(day),
               weekday=day.isoweekday() % 7 + 1)
        approved = submit(200)
        submit(409, space_id=rooms['204'])
        submit(200, space_id=rooms['204'], start_time='11:00', end_time='12:00')
        self.login('teacher1')
        pending = submit(200, space_id=rooms['443'], usage_date=str(day + timedelta(days=1)))
        submit(409, space_id=rooms['443'], usage_date=str(day + timedelta(days=1)))
        self.login('student1')
        request = dict(space_id=rooms['203'], usage_date=str(day), start_time='10:00',
                       end_time='11:00', purpose_type='meeting')
        self.assertEqual(self.client.post('/api/booking/requests', data=request).status_code, 409)
        self.login()
        disable = self.client.patch(f"/api/space/classrooms/{rooms['443']}/active", data={'is_active': 'false'})
        self.assertEqual(disable.status_code, 200)
        submit(409, space_id=rooms['443'])
        self.assertEqual(self.client.put(f"{path}/{pending['id']}", data={'status': 'approved'}).status_code, 409)
        move = dict(original_date=str(day), action='move', new_space_id=rooms['443'])
        self.assertEqual(self.client.post(f"{path}/{approved['id']}/exceptions", data=move).status_code, 409)

    def test_guest_queries_media_and_maps(self):
        rooms = self.client.get('/api/space/classrooms')
        self.assertEqual(rooms.status_code, 200)
        room = rooms.json()['data'][0]
        detail = self.client.get(f"/api/space/classrooms/{room['id']}").json()['data']
        self.assertTrue(detail['images'])
        self.assertTrue(detail['is_demo'])
        self.assertEqual(self.client.get(f"/api/space/classrooms/{room['id']}/images").status_code, 200)
        floor = self.client.get(f"/api/space/floors/{detail['floor_id']}").json()['data']
        self.assertIn(room['id'], [marker['id'] for marker in floor['markers']])
        self.assertEqual(self.client.get('/api/space/floors').status_code, 200)
        self.assertEqual(self.client.get('/space/').status_code, 200)
        png = self.client.get('/space/assets/demo-panorama.png')
        self.assertEqual(png.status_code, 200)
        self.assertTrue(png.content.startswith(b'\x89PNG'))
        self.assertEqual(self.client.get('/space/assets/demo-plan.svg').status_code, 200)
        self.assertEqual(self.client.get('/space/vendor/pannellum.js').status_code, 200)

    def test_guests_students_teachers_denied_all_mutations(self):
        paths = [('POST', '/classrooms'), ('PUT', '/classrooms/1'), ('DELETE', '/classrooms/1'),
                 ('PATCH', '/classrooms/1/active'), ('POST', '/floors'), ('PUT', '/floors/1'),
                 ('POST', '/classrooms/1/images'), ('PUT', '/classrooms/1/images/1'), ('DELETE', '/classrooms/1/images/1')]
        for username, expected in ((None, 401), ('student1', 403), ('teacher1', 403)):
            self.client.cookies.clear()
            if username:
                self.login(username)
            for method, path in paths:
                with self.subTest(user=username, method=method, path=path):
                    self.assertEqual(self.client.request(method, '/api/space' + path).status_code, expected)

    def test_create_shared_record_and_update_stable_id(self):
        room = self.create()
        row = self.conn.execute('SELECT * FROM spaces WHERE id=%s', (room['id'],)).fetchone()
        self.assertEqual(row['code'], 'TEST-A')
        response = self.client.put(f"/api/space/classrooms/{room['id']}", data={'code': 'TEST-B', 'name': '新名稱', 'capacity': 42, 'equipment': '白板'})
        self.assertEqual(response.status_code, 200, response.text)
        row = self.conn.execute('SELECT * FROM spaces WHERE id=%s', (room['id'],)).fetchone()
        self.assertEqual((row['id'], row['code'], row['name'], row['capacity']), (room['id'], 'TEST-B', '新名稱', 42))

    def test_duplicate_and_invalid_capacity(self):
        self.create()
        for changes, expected in (({}, 409), ({'code': 'Other', 'capacity': 0}, 400), ({'code': 'Other', 'capacity': -3}, 400)):
            response = self.client.post('/api/space/classrooms', data={'code': 'TEST-A', 'name': 'A', 'capacity': 1} | changes)
            self.assertEqual(response.status_code, expected, response.text)

    def test_create_rolls_back_if_extension_invalid(self):
        self.login()
        response = self.client.post('/api/space/classrooms', data={'code': 'ROLLBACK', 'name': 'A', 'capacity': 1, 'floor_id': 999999})
        self.assertEqual(response.status_code, 409)
        self.assertIsNone(self.conn.execute("SELECT id FROM spaces WHERE code='ROLLBACK'").fetchone())

    def test_update_rolls_back_if_extension_invalid(self):
        room = self.create()
        response = self.client.put(f"/api/space/classrooms/{room['id']}", data={'code': 'CHANGED', 'name': 'A', 'capacity': 4, 'floor_id': 999999})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.conn.execute('SELECT code FROM spaces WHERE id=%s', (room['id'],)).fetchone()['code'], 'TEST-A')

    def test_unreferenced_delete(self):
        room = self.create()
        self.assertEqual(self.client.delete(f"/api/space/classrooms/{room['id']}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/space/classrooms/{room['id']}").status_code, 404)
        self.assertIsNone(self.conn.execute('SELECT * FROM space_details WHERE space_id=%s', (room['id'],)).fetchone())

    def test_references_protected_including_cascade_set_null(self):
        room = self.create()
        for number, action in enumerate(('RESTRICT', 'CASCADE', 'SET NULL')):
            name = 'space_test_reference_' + str(number)
            # Fixtures in the isolated schema, not real Booking/Course tables.
            self.conn.execute(sql.SQL('CREATE TABLE {} (space_id INTEGER REFERENCES spaces(id) ON DELETE {})').format(sql.Identifier(name), sql.SQL(action)))
            self.conn.execute(sql.SQL('INSERT INTO {} VALUES (%s)').format(sql.Identifier(name)), (room['id'],))
            self.assertEqual(self.client.delete(f"/api/space/classrooms/{room['id']}").status_code, 409)
            result = self.client.patch(f"/api/space/classrooms/{room['id']}/active", data={'is_active': 'false'})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(self.conn.execute(sql.SQL('SELECT space_id FROM {}').format(sql.Identifier(name))).fetchone()['space_id'], room['id'])
            self.conn.execute(sql.SQL('DELETE FROM {}').format(sql.Identifier(name)))
        self.assertNotIn(room['id'], [r['id'] for r in self.client.get('/api/space/classrooms').json()['data']])
        detail = self.client.get(f"/api/space/classrooms/{room['id']}").json()['data']
        self.assertFalse(detail['is_active'])
        self.assertIn(room['id'], [r['id'] for r in self.client.get('/api/space/classrooms?active_only=false').json()['data']])

    def test_non_id_reference_protected(self):
        room = self.create()
        self.conn.execute('CREATE TABLE space_test_code_reference (room_code TEXT REFERENCES spaces(code) ON DELETE CASCADE)')
        self.conn.execute('INSERT INTO space_test_code_reference VALUES (%s)', (room['code'],))
        self.assertEqual(self.client.delete(f"/api/space/classrooms/{room['id']}").status_code, 409)

    def test_floor_marker_and_filters(self):
        self.login()
        floor = self.client.post('/api/space/floors', data={'name': '測試 F', 'plan_url': '/space/assets/demo-plan.svg'}).json()['data']
        room = self.create(floor_id=floor['id'], marker_x=23.5, marker_y=78)
        plan = self.client.get(f"/api/space/floors/{floor['id']}").json()['data']
        self.assertEqual((plan['markers'][0]['id'], plan['markers'][0]['marker_x']), (room['id'], 23.5))
        query = f"/api/space/classrooms?q=test-a&floor_id={floor['id']}&min_capacity=30&max_capacity=30"
        self.assertEqual([r['id'] for r in self.client.get(query).json()['data']], [room['id']])
        self.assertEqual(self.client.get('/api/space/classrooms?q=%25').json()['data'], [])
        result = self.client.put(f"/api/space/floors/{floor['id']}", data={'name': '改名', 'plan_url': ''})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['data']['plan_url'], '')
        self.client.patch(f"/api/space/classrooms/{room['id']}/active", data={'is_active': False})
        self.assertEqual(self.client.get(f"/api/space/floors/{floor['id']}").json()['data']['markers'], [])

    def test_missing_resources(self):
        room = self.create()
        self.assertIsNone(room['floor_plan'])
        self.assertIsNone(room['marker_x'])
        self.assertEqual(room['images'], [])

    def test_media_create_update_delete_and_ownership(self):
        room = self.create()
        path = f"/api/space/classrooms/{room['id']}/images"
        response = self.client.post(path, data={'kind': 'panorama', 'url': '/space/assets/demo-panorama.png', 'is_demo': True})
        self.assertEqual(response.status_code, 201, response.text)
        media = response.json()['data']
        self.assertEqual(media['space_id'], room['id'])
        self.assertEqual(self.client.post(path, data={'kind': 'panorama', 'url': media['url']}).status_code, 409)
        other = self.create(code='OTHER')
        self.assertEqual(self.client.delete(f"/api/space/classrooms/{other['id']}/images/{media['id']}").status_code, 404)
        self.assertEqual(self.client.put(path + f"/{media['id']}", data={'kind': 'photo', 'url': '/space/assets/demo-plan.svg', 'caption': '更新'}).status_code, 200)
        self.assertEqual(self.client.delete(path + f"/{media['id']}").status_code, 200)
        self.assertEqual(self.client.get(path).json()['data'], [])

    def test_initialization_idempotent_preserves_edits_and_deleted_media(self):
        from modules.space import db
        room = self.conn.execute('SELECT id FROM spaces ORDER BY id LIMIT 1').fetchone()
        self.conn.execute("UPDATE space_details SET description='維護內容',is_active=FALSE WHERE space_id=%s", (room['id'],))
        self.conn.execute('DELETE FROM space_images WHERE space_id=%s', (room['id'],))
        before = self.conn.execute('SELECT count(*) AS n FROM space_details').fetchone()['n']
        db.create_tables()
        db.insert_test_data()
        db.insert_test_data()
        self.assertEqual(self.conn.execute('SELECT count(*) AS n FROM space_details').fetchone()['n'], before)
        detail = self.client.get(f"/api/space/classrooms/{room['id']}").json()['data']
        self.assertEqual(detail['description'], '維護內容')
        self.assertFalse(detail['is_active'])
        self.assertEqual(detail['images'], [])

    def test_invalid_queries_missing_ids_and_unsafe_media(self):
        for query in ('min_capacity=0', 'min_capacity=20&max_capacity=10', 'floor_id=no', 'active_only=maybe'):
            self.assertEqual(self.client.get('/api/space/classrooms?' + query).status_code, 400)
        self.assertEqual(self.client.get('/api/space/classrooms/999999').status_code, 404)
        self.assertEqual(self.client.get('/api/space/floors/999999').status_code, 404)
        room = self.create()
        self.assertEqual(self.client.post(f"/api/space/classrooms/{room['id']}/images", data={'kind': 'photo', 'url': 'javascript:alert(1)'}).status_code, 400)

    def test_stale_admin_and_cross_origin_blocked(self):
        self.login()
        response = self.client.post('/api/space/floors', data={'name': 'X'}, headers={'origin': 'https://other.example'})
        self.assertEqual(response.status_code, 403)
        self.conn.execute("UPDATE users SET role='student' WHERE username='admin'")
        self.assertEqual(self.client.post('/api/space/floors', data={'name': 'X'}).status_code, 403)

    def test_database_errors_sanitized(self):
        with patch('modules.space.router.get_connection', side_effect=RuntimeError('secret-password')):
            response = self.client.get('/api/space/classrooms')
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('secret-password', response.text)

    def test_original_auth_register_approve_login_logout(self):
        response = self.client.post('/api/auth/register', data={'username': 'spacetestuser', 'password': '1234', 'name': 'Space 測試', 'role': 'teacher'})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.client.post('/api/auth/login', data={'username': 'spacetestuser', 'password': '1234'}).status_code, 403)
        self.login()
        users = self.client.get('/api/auth/users').json()
        user = next(u for u in users if u['username'] == 'spacetestuser')
        self.assertEqual(self.client.post(f"/api/auth/users/{user['id']}/approve", data={'role': 'teacher'}).status_code, 200)
        self.login('spacetestuser')
        self.assertEqual(self.client.get('/api/auth/me').json()['role'], 'teacher')
        self.assertEqual(self.client.post('/api/auth/logout').status_code, 200)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)

    def test_official_catalog_upgrade_keeps_ids_historical_references_and_demo_separate(self):
        from modules.space.official import install_catalog

        old_ids = self.conn.execute("SELECT id,code FROM spaces ORDER BY id").fetchall()
        self.conn.execute('CREATE TABLE space_test_history (space_id INTEGER REFERENCES spaces(id))')
        self.conn.execute("INSERT INTO space_test_history SELECT id FROM spaces WHERE code='443'")
        report = install_catalog(self.conn)
        self.assertEqual(report['matched'], 4)
        self.assertEqual(report, install_catalog(self.conn))
        self.assertIn('443', {row['code'] for row in report['retained_conflicts']})
        self.assertEqual(self.conn.execute('SELECT space_id FROM space_test_history').fetchone()['space_id'], old_ids[3]['id'])
        with patch.dict(os.environ, {'SPACE_TEST_MODE': '0'}):
            floors = self.client.get('/api/space/floors').json()['data']
            self.assertEqual([f['name'] for f in floors], ['B1','1F','2F','3F','4F','5F'])
            spaces = self.client.get('/api/space/classrooms?include_directory=true').json()['data']
            self.assertEqual(len(spaces), 124)
            by_code = {room['code']: room for room in spaces}
            for row in old_ids:
                self.assertEqual(by_code[row['code']]['id'], row['id'])
            self.assertIsNone(by_code['441']['capacity'])
            self.assertEqual(by_code['443']['capacity'], 50)
            self.assertEqual(by_code['443']['name'], '一般教室')
            self.assertEqual(by_code['5003～5119']['count'], 75)
            self.assertNotIn('5003', by_code)
            self.assertEqual(self.client.get('/api/space/classrooms?bookable_only=true&include_directory=true').json()['data'], [])
            self.assertEqual(self.client.get('/api/space/classrooms?q=管443').json()['data'][0]['code'], '443')
            detail = self.client.get(f"/api/space/classrooms/{old_ids[3]['id']}").json()['data']
            self.assertTrue(detail['images'])
            self.assertTrue(all(img['kind'] == 'photo' and not img['is_demo'] for img in detail['images']))
            for floor, total in zip(floors, (13,19,26,30,30,5)):
                self.assertEqual(len(self.client.get(f"/api/space/floors/{floor['id']}").json()['data']['markers']), total)
            unknown = self.client.get('/api/space/directory/B03').json()['data']
            fields = {k: unknown[k] for k in ('code','name','floor_id','space_type','marker_x','marker_y')}
            self.assertEqual(self.client.patch('/api/space/directory/B03', data=fields).status_code, 401)
            self.login()
            patch_result = self.client.patch('/api/space/directory/B03', data=fields | {'description': '補充紀錄'})
            self.assertEqual(patch_result.json()['data']['description'], '補充紀錄')
            self.assertIsNone(self.conn.execute("SELECT id FROM spaces WHERE code='B03'").fetchone())
            self.assertEqual(self.client.post('/api/space/classrooms', data=fields | {'capacity': 20, 'is_bookable': True}).status_code, 400)
            promoted = self.client.post('/api/space/classrooms', data=fields | {'capacity': 20}).json()['data']
            self.assertIsNotNone(promoted['id'])
            self.assertFalse(promoted['is_bookable'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
