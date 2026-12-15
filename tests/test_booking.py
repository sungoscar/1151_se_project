# ==========================================================
# tests/test_booking.py
# Booking 模組單元測試（驗證時間規則、物品解析、權限檢查與退件流程）
# 執行方式：uv run python -m unittest tests/test_booking.py -v
# ==========================================================

import unittest
from datetime import date, time, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from modules.booking import router as booking_router
from modules.booking.service import (
    check_course_conflicts,
    now_taipei,
    parse_items_json,
    validate_booking_datetime,
)


def make_request(session: dict | None = None):
    return SimpleNamespace(session=session if session is not None else {})


class TestBookingServiceValidation(unittest.TestCase):
    def test_valid_future_half_hour_slot(self):
        tomorrow = (now_taipei().date() + timedelta(days=1)).isoformat()
        u_date, s_time, e_time = validate_booking_datetime(tomorrow, "08:30", "10:00")
        self.assertEqual(u_date, date.fromisoformat(tomorrow))
        self.assertEqual(s_time, time(8, 30))
        self.assertEqual(e_time, time(10, 0))

    def test_reject_non_half_hour(self):
        tomorrow = (now_taipei().date() + timedelta(days=1)).isoformat()
        with self.assertRaises(HTTPException) as ctx:
            validate_booking_datetime(tomorrow, "08:15", "10:00")
        self.assertEqual(ctx.exception.status_code, 400)

    def test_reject_outside_open_hours(self):
        tomorrow = (now_taipei().date() + timedelta(days=1)).isoformat()
        with self.assertRaises(HTTPException) as ctx1:
            validate_booking_datetime(tomorrow, "07:30", "09:00")
        self.assertEqual(ctx1.exception.status_code, 400)

        with self.assertRaises(HTTPException) as ctx2:
            validate_booking_datetime(tomorrow, "20:00", "22:30")
        self.assertEqual(ctx2.exception.status_code, 400)

    def test_reject_past_date(self):
        yesterday = (now_taipei().date() - timedelta(days=1)).isoformat()
        with self.assertRaises(HTTPException) as ctx:
            validate_booking_datetime(yesterday, "10:00", "12:00")
        self.assertEqual(ctx.exception.status_code, 400)

    def test_reject_start_not_before_end(self):
        tomorrow = (now_taipei().date() + timedelta(days=1)).isoformat()
        with self.assertRaises(HTTPException) as ctx:
            validate_booking_datetime(tomorrow, "14:00", "14:00")
        self.assertEqual(ctx.exception.status_code, 400)

    def test_parse_items_json_merges_duplicates(self):
        parsed = parse_items_json('[{"item_id": 2, "qty": 1}, {"item_id": 1, "qty": 1}, {"item_id": 2, "qty": 2}]')
        self.assertEqual(parsed, [{"item_id": 1, "qty": 1}, {"item_id": 2, "qty": 3}])

    def test_parse_items_json_rejects_non_positive_qty(self):
        with self.assertRaises(HTTPException) as ctx:
            parse_items_json('[{"item_id": 1, "qty": 0}]')
        self.assertEqual(ctx.exception.status_code, 400)

    def test_check_course_conflicts_with_weekly_and_exceptions(self):
        mock_conn = MagicMock()
        # has_table checks: course_schedules, course_courses, course_schedule_exceptions
        mock_conn.execute.return_value.fetchone.side_effect = [
            {"tbl": "course_schedules"},
            {"tbl": "course_courses"},
            {"tbl": "course_schedule_exceptions"},
            {"tbl": "course_schedules"},
            {"tbl": "course_courses"},
            {"tbl": "course_schedule_exceptions"},
            {"tbl": "course_schedules"},
            {"tbl": "course_courses"},
            {"tbl": "course_schedule_exceptions"},
        ]
        weekly_sched = {
            "id": 10,
            "course_id": 1,
            "space_id": 5,
            "schedule_type": "weekly",
            "usage_date": None,
            "start_date": date(2026, 12, 1),
            "end_date": date(2026, 12, 31),
            "weekday": 2,  # 週二: 12/1, 12/8, 12/15, 12/22, 12/29
            "start_time": "09:10",
            "end_time": "12:00",
            "status": "approved",
            "course_name": "軟體工程",
            "teacher_name": "王老師",
        }
        exceptions = [
            # 12/15 單週取消 -> 釋放占用
            {
                "schedule_id": 10,
                "original_date": date(2026, 12, 15),
                "action": "cancel",
                "new_date": None,
                "new_space_id": None,
                "new_start_time": None,
                "new_end_time": None,
            },
            # 12/22 調課至 12/23 14:00-16:00
            {
                "schedule_id": 10,
                "original_date": date(2026, 12, 22),
                "action": "move",
                "new_date": date(2026, 12, 23),
                "new_space_id": 5,
                "new_start_time": "14:00",
                "new_end_time": "16:00",
            },
        ]
        mock_conn.execute.return_value.fetchall.side_effect = [
            [weekly_sched], exceptions,
            [weekly_sched], exceptions,
            [weekly_sched], exceptions,
        ]

        # 12/08 正常週二 10:00-11:00 -> 衝突
        c1 = check_course_conflicts(mock_conn, 5, date(2026, 12, 8), time(10, 0), time(11, 0))
        self.assertEqual(len(c1), 1)
        self.assertEqual(c1[0]["source"], "course")

        # 12/15 單週取消 -> 無衝突
        c2 = check_course_conflicts(mock_conn, 5, date(2026, 12, 15), time(10, 0), time(11, 0))
        self.assertEqual(c2, [])

        # 12/23 調課後新時段 15:00-16:00 -> 衝突
        c3 = check_course_conflicts(mock_conn, 5, date(2026, 12, 23), time(15, 0), time(16, 0))
        self.assertEqual(len(c3), 1)


class TestBookingRouterPermissions(unittest.TestCase):
    def test_unauthenticated_returns_401(self):
        req = make_request({})
        with self.assertRaises(HTTPException) as ctx1:
            booking_router.list_spaces(req)
        self.assertEqual(ctx1.exception.status_code, 401)

        with self.assertRaises(HTTPException) as ctx2:
            booking_router.create_booking_request(
                req,
                request_type="items_only",
                space_id=None,
                usage_date="2099-01-01",
                start_time="10:00",
                end_time="11:00",
                purpose_type="item_only",
                purpose_detail="test",
                delegated_teacher_id=None,
                items_json="[]",
            )
        self.assertEqual(ctx2.exception.status_code, 401)

    def test_items_only_requires_at_least_one_item(self):
        req = make_request({"user_id": 2, "name": "Student", "role": "student"})
        tomorrow = (now_taipei().date() + timedelta(days=1)).isoformat()
        with self.assertRaises(HTTPException) as ctx:
            booking_router.create_booking_request(
                req,
                request_type="items_only",
                space_id=None,
                usage_date=tomorrow,
                start_time="10:00",
                end_time="11:00",
                purpose_type="item_only",
                purpose_detail="忘記拿水壺",
                delegated_teacher_id=None,
                items_json="[]",
            )
        self.assertEqual(ctx.exception.status_code, 400)

    def test_admin_endpoint_rejects_student_403(self):
        req = make_request({"user_id": 3, "name": "Student", "role": "student"})
        with self.assertRaises(HTTPException) as ctx:
            booking_router.admin_list_requests(req, status=None, space_id=None)
        self.assertEqual(ctx.exception.status_code, 403)

    def test_admin_reject_allows_empty_comment(self):
        req = make_request({"user_id": 1, "name": "Admin", "role": "admin"})
        mock_conn = MagicMock()
        mock_conn.__enter__.return_value = mock_conn
        mock_conn.__exit__.return_value = False
        mock_conn.execute.return_value.fetchone.side_effect = [
            {"id": 1, "username": "admin", "name": "Admin", "role": "admin", "status": "active"},
            {"status": "pending"},
        ]
        with patch("modules.booking.router.get_connection", return_value=mock_conn):
            res = booking_router.admin_reject_request(req, booking_id=10, review_comment="")
            self.assertEqual(res["message"], "已退件")

    def test_non_department_classroom_booking_rejected_403(self):
        req = make_request({"user_id": 2, "name": "Student", "role": "student"})
        mock_conn = MagicMock()
        mock_conn.__enter__.return_value = mock_conn
        mock_conn.__exit__.return_value = False
        mock_conn.execute.return_value.fetchone.side_effect = [
            {"id": 2, "username": "student1", "name": "Student", "role": "student", "status": "active"},
            {"id": 99, "code": "268"},
        ]
        tomorrow = (now_taipei().date() + timedelta(days=1)).isoformat()
        with patch("modules.booking.router.get_connection", return_value=mock_conn):
            with self.assertRaises(HTTPException) as ctx:
                booking_router.create_booking_request(
                    req,
                    request_type="space_and_items",
                    space_id=99,
                    usage_date=tomorrow,
                    start_time="10:00",
                    end_time="11:00",
                    purpose_type="meeting",
                    purpose_detail="",
                    delegated_teacher_id=None,
                    items_json="[]",
                )
            self.assertEqual(ctx.exception.status_code, 403)

    def test_admin_delete_item_blocks_when_referenced(self):
        req = make_request({"user_id": 1, "name": "Admin", "role": "admin"})
        mock_conn = MagicMock()
        mock_conn.__enter__.return_value = mock_conn
        mock_conn.__exit__.return_value = False
        mock_conn.execute.return_value.fetchone.side_effect = [
            {"id": 1, "username": "admin", "name": "Admin", "role": "admin", "status": "active"},
            {"id": 5, "name": "投影筆"},
            {"?column?": 1},
        ]
        with patch("modules.booking.router.get_connection", return_value=mock_conn):
            with self.assertRaises(HTTPException) as ctx:
                booking_router.admin_delete_item(req, item_id=5)
            self.assertEqual(ctx.exception.status_code, 409)

    def test_admin_delete_unused_item_succeeds(self):
        req = make_request({"user_id": 1, "name": "Admin", "role": "admin"})
        mock_conn = MagicMock()
        mock_conn.__enter__.return_value = mock_conn
        mock_conn.__exit__.return_value = False
        mock_conn.execute.return_value.fetchone.side_effect = [
            {"id": 1, "username": "admin", "name": "Admin", "role": "admin", "status": "active"},
            {"id": 771, "name": "測試"},
            None,
        ]
        with patch("modules.booking.router.get_connection", return_value=mock_conn):
            res = booking_router.admin_delete_item(req, item_id=771)
            self.assertIn("已刪除物品", res["message"])


if __name__ == "__main__":
    unittest.main()
