# ============================================================
# modules/course/router.py
# 功能：排課模組的 API
# ============================================================

from datetime import date, datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request

from core.auth import check_login
from core.database import get_connection

router = APIRouter(prefix="/api/course", tags=["排課模組"])


def _require_roles(user: dict, *roles: str):
    if user.get("role") not in roles:
        raise HTTPException(status_code=403, detail="目前角色無權限執行此操作")


def _row_to_dict(row) -> dict:
    return dict(row) if isinstance(row, dict) else {}


def _parse_date(val: Optional[str], field_name: str) -> Optional[date]:
    if val is None or str(val).strip() == "":
        return None
    try:
        return date.fromisoformat(str(val).strip())
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{field_name} 日期格式須為 YYYY-MM-DD")


def _parse_hhmm(val: str, field_name: str) -> str:
    s = (val or "").strip()
    try:
        parsed = datetime.strptime(s, "%H:%M")
        return parsed.strftime("%H:%M")
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{field_name} 時間格式須為 HH:MM（24 小時制）")


def _time_overlaps(start_a: str, end_a: str, start_b: str, end_b: str) -> bool:
    return start_a < end_b and start_b < end_a


def _expand_schedule_occurrences(schedule: dict, exceptions: list[dict]) -> list[dict]:
    """產生套用單週例外後的實際排課場次清單（日期、空間、時間）。"""
    sched_id = schedule["id"]
    space_id = schedule["space_id"]
    start_time = str(schedule["start_time"])[:5]
    end_time = str(schedule["end_time"])[:5]
    sched_type = schedule["schedule_type"]

    exc_by_orig_date: dict[str, list[dict]] = {}
    for ex in exceptions:
        if ex["schedule_id"] == sched_id:
            orig_key = str(ex["original_date"])
            exc_by_orig_date.setdefault(orig_key, []).append(ex)

    raw_dates: list[date] = []
    if sched_type == "single":
        if schedule.get("usage_date"):
            d = schedule["usage_date"] if isinstance(schedule["usage_date"], date) else date.fromisoformat(str(schedule["usage_date"]))
            raw_dates.append(d)
    elif sched_type == "weekly":
        s_date = schedule["start_date"] if isinstance(schedule["start_date"], date) else date.fromisoformat(str(schedule["start_date"]))
        e_date = schedule["end_date"] if isinstance(schedule["end_date"], date) else date.fromisoformat(str(schedule["end_date"]))
        target_weekday = int(schedule["weekday"])  # ISO 1 (Mon) .. 7 (Sun)
        cur = s_date
        while cur <= e_date:
            if cur.isoweekday() == target_weekday:
                raw_dates.append(cur)
            cur += timedelta(days=1)

    occurrences: list[dict] = []
    for d in raw_dates:
        d_str = d.isoformat()
        matched_exs = exc_by_orig_date.get(d_str, [])
        if not matched_exs:
            occurrences.append({
                "schedule_id": sched_id,
                "course_id": schedule["course_id"],
                "space_id": space_id,
                "date": d_str,
                "start_time": start_time,
                "end_time": end_time,
                "status": schedule["status"],
                "is_exception": False,
            })
            continue

        for ex in matched_exs:
            action = ex["action"]
            if action == "cancel":
                continue
            elif action == "move":
                new_d = ex["new_date"] if isinstance(ex["new_date"], date) else date.fromisoformat(str(ex["new_date"]))
                occurrences.append({
                    "schedule_id": sched_id,
                    "course_id": schedule["course_id"],
                    "space_id": ex["new_space_id"] or space_id,
                    "date": new_d.isoformat(),
                    "start_time": str(ex["new_start_time"])[:5] if ex["new_start_time"] else start_time,
                    "end_time": str(ex["new_end_time"])[:5] if ex["new_end_time"] else end_time,
                    "status": schedule["status"],
                    "is_exception": True,
                })

    return occurrences


def _today():
    return datetime.now(ZoneInfo("Asia/Taipei")).date()


def _validate_dates(kind, usage, start, end, weekday, *, ongoing=False):
    if kind == "single":
        if not usage or usage < _today():
            raise HTTPException(400, "請選擇今天或以後的上課日期")
        return
    if not start or not end or not weekday or not 1 <= weekday <= 7:
        raise HTTPException(400, "每週排課須填寫起訖日期與星期")
    if not ongoing and start < _today():
        raise HTTPException(400, "排課起始日期不能早於今天")
    first = max(start, _today())
    if (end - first).days < (weekday - first.isoweekday()) % 7:
        raise HTTPException(400, "日期範圍內沒有符合指定星期的上課日")


def _lock_room(conn, space_id):
    # 與空間停用及借用核准共用同一列鎖，取得鎖後再讀最新狀態。
    if not conn.execute("SELECT id FROM spaces WHERE id=%s FOR UPDATE", (space_id,)).fetchone():
        raise HTTPException(404, "找不到指定教室")
    if conn.execute("SELECT 1 FROM space_details WHERE space_id=%s AND (NOT is_active OR is_demo)",
                    (space_id,)).fetchone():
        raise HTTPException(409, "此教室已停用或為示範空間，請重新選擇教室")


def _check_conflicts(conn, schedule, exceptions):
    """依實際場次檢查，包括調課後的教室和時間。"""
    course = conn.execute("SELECT teacher_id FROM course_courses WHERE id=%s FOR SHARE",
                          (schedule["course_id"],)).fetchone()
    teacher = course["teacher_id"]
    # 不同教室的同一教師也必須依序核定。
    conn.execute("SELECT id FROM users WHERE id=%s FOR UPDATE", (teacher,))
    events = _expand_schedule_occurrences(schedule, exceptions)
    if not events:
        raise HTTPException(400, "此排課沒有有效的上課日")
    rooms = {schedule["space_id"]} | {e["space_id"] for e in events}
    for room in sorted(rooms):
        _lock_room(conn, room)

    by_day = {}
    def overlaps(event):
        return [e for e in by_day.get(event["date"], [])
                if _time_overlaps(e["start_time"], e["end_time"], event["start_time"], event["end_time"])]

    for event in events:
        if overlaps(event):
            raise HTTPException(409, "調課後與同一課程的其他場次重疊")
        by_day.setdefault(event["date"], []).append(event)

    result = dict(approved_course_conflicts=[], pending_course_overlaps=[],
                  approved_booking_conflicts=[], pending_booking_conflicts=[])
    others = conn.execute("""
        SELECT s.*, c.teacher_id FROM course_schedules s
        JOIN course_courses c ON c.id=s.course_id WHERE s.id<>%s
    """, (schedule["id"],)).fetchall()
    changes = conn.execute("SELECT * FROM course_schedule_exceptions").fetchall()
    for other in others:
        for event in _expand_schedule_occurrences(other, changes):
            for target in overlaps(event):
                same_room = event["space_id"] == target["space_id"]
                if not same_room and other["teacher_id"] != teacher:
                    continue
                if (same_room and other["course_id"] == schedule["course_id"]
                        and event["start_time"] == target["start_time"] and event["end_time"] == target["end_time"]):
                    raise HTTPException(409, "同一課程已在此教室及時段提報或核定，請勿重複送出")
                if other["status"] == "approved":
                    if not same_room and schedule["status"] == "approved":
                        raise HTTPException(409, f"授課教師在 {event['date']} 此時段已有其他正式課程")
                    key = "approved_course_conflicts"
                else:
                    key = "pending_course_overlaps"
                result[key].append(dict(event, source="course"))

    bookings = conn.execute("""
        SELECT id, space_id, usage_date, start_time, end_time, status FROM booking_requests
        WHERE space_id=ANY(%s) AND request_type='space_and_items'
          AND status IN ('pending','approved','checked_out')
    """, (list(rooms),)).fetchall()
    for row in bookings:
        item = dict(source="booking", booking_id=row["id"], space_id=row["space_id"],
                    date=str(row["usage_date"]), start_time=str(row["start_time"])[:5],
                    end_time=str(row["end_time"])[:5], status=row["status"])
        if any(e["space_id"] == item["space_id"] for e in overlaps(item)):
            key = "pending_booking_conflicts" if row["status"] == "pending" else "approved_booking_conflicts"
            result[key].append(item)
    result["has_hard_conflict"] = bool(result["approved_course_conflicts"] or result["approved_booking_conflicts"])
    if schedule["status"] == "approved" and result["has_hard_conflict"]:
        raise HTTPException(409, detail={"message": "此教室時段已有正式課程或已核准的借用", "conflicts": result})
    return result


@router.get("/health")
def course_health():
    return {"module": "course", "status": "ok"}


@router.get("/courses")
def list_courses(request: Request, user: dict = Depends(check_login)):
    with get_connection() as conn:
        if user["role"] == "admin":
            rows = conn.execute(
                """
                SELECT c.*, u.name AS teacher_name, u.username AS teacher_username
                FROM course_courses c
                JOIN users u ON c.teacher_id = u.id
                ORDER BY c.id DESC
                """
            ).fetchall()
        elif user["role"] == "teacher":
            rows = conn.execute(
                """
                SELECT c.*, u.name AS teacher_name, u.username AS teacher_username
                FROM course_courses c
                JOIN users u ON c.teacher_id = u.id
                WHERE c.teacher_id = %s
                ORDER BY c.id DESC
                """,
                (user["id"],),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT c.id, c.course_name, c.teacher_id, c.description, u.name AS teacher_name
                FROM course_courses c
                JOIN users u ON c.teacher_id = u.id
                ORDER BY c.id DESC
                """
            ).fetchall()
    return {"courses": [_row_to_dict(r) for r in rows]}


@router.post("/courses")
def create_course(
    request: Request,
    course_name: str = Form(...),
    description: Optional[str] = Form(None),
    teacher_id: Optional[int] = Form(None),
    user: dict = Depends(check_login),
):
    _require_roles(user, "teacher", "admin")
    name = (course_name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="請填寫課程名稱（course_name）")

    target_teacher_id = user["id"] if user["role"] == "teacher" else (teacher_id or user["id"])

    with get_connection() as conn:
        t_row = conn.execute("SELECT id, role FROM users WHERE id = %s", (target_teacher_id,)).fetchone()
        if not t_row:
            raise HTTPException(status_code=404, detail="找不到指定的教師帳號")

        created = conn.execute(
            """
            INSERT INTO course_courses (course_name, teacher_id, description)
            VALUES (%s, %s, %s)
            RETURNING *
            """,
            (name, target_teacher_id, (description or "").strip() or None),
        ).fetchone()

    return {"course": _row_to_dict(created)}


@router.put("/courses/{course_id}")
def update_course(
    course_id: int,
    request: Request,
    course_name: Optional[str] = Form(None),
    description: Optional[str] = Form(None),
    teacher_id: Optional[int] = Form(None),
    user: dict = Depends(check_login),
):
    _require_roles(user, "teacher", "admin")
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM course_courses WHERE id = %s FOR UPDATE", (course_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到指定的課程")
        existing = _row_to_dict(row)

        if user["role"] == "teacher" and existing["teacher_id"] != user["id"]:
            raise HTTPException(status_code=403, detail="無權限修改其他教師的課程")

        new_name = (course_name if course_name is not None else existing["course_name"]).strip()
        if not new_name:
            raise HTTPException(status_code=400, detail="課程名稱不可為空")

        new_desc = (description.strip() or None) if description is not None else existing["description"]
        new_teacher_id = existing["teacher_id"]
        if user["role"] == "admin" and teacher_id is not None:
            t_row = conn.execute("SELECT id FROM users WHERE id = %s", (teacher_id,)).fetchone()
            if not t_row:
                raise HTTPException(status_code=404, detail="找不到指定的教師帳號")
            new_teacher_id = teacher_id

        updated = conn.execute(
            """
            UPDATE course_courses
            SET course_name = %s, description = %s, teacher_id = %s
            WHERE id = %s
            RETURNING *
            """,
            (new_name, new_desc, new_teacher_id, course_id),
        ).fetchone()
        if new_teacher_id != existing["teacher_id"]:
            schedules = conn.execute(
                "SELECT * FROM course_schedules WHERE course_id=%s AND status='approved'", (course_id,)
            ).fetchall()
            for schedule in schedules:
                changes = conn.execute("SELECT * FROM course_schedule_exceptions WHERE schedule_id=%s",
                                       (schedule["id"],)).fetchall()
                if any(e["date"] >= _today().isoformat() for e in _expand_schedule_occurrences(schedule, changes)):
                    _check_conflicts(conn, schedule, changes)

    return {"course": _row_to_dict(updated)}


@router.delete("/courses/{course_id}")
def delete_course(
    course_id: int,
    request: Request,
    user: dict = Depends(check_login),
):
    _require_roles(user, "teacher", "admin")
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM course_courses WHERE id = %s", (course_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到指定的課程")
        existing = _row_to_dict(row)

        if user["role"] == "teacher":
            if existing["teacher_id"] != user["id"]:
                raise HTTPException(status_code=403, detail="無權限刪除其他教師的課程")
            approved_cnt = conn.execute(
                "SELECT COUNT(*) AS cnt FROM course_schedules WHERE course_id = %s AND status = 'approved'",
                (course_id,),
            ).fetchone()["cnt"]
            if approved_cnt > 0:
                raise HTTPException(status_code=403, detail="此課程已有核定之正式排課，僅可由管理員刪除")

        conn.execute("DELETE FROM course_schedules WHERE course_id = %s", (course_id,))
        conn.execute("DELETE FROM course_courses WHERE id = %s", (course_id,))

    return {"deleted": True, "id": course_id}


@router.get("/conflicts")
def list_schedule_conflicts(request: Request, user: dict = Depends(check_login)):
    """管理員／教師檢視所有排課時間衝突清單（包含尚未核准之 pending 彼此重疊、與正式排課或借用衝突）。"""
    _require_roles(user, "teacher", "admin")
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT s.*, c.course_name, c.teacher_id,
                   u.name AS teacher_name, sp.code AS space_code, sp.name AS space_name
            FROM course_schedules s
            JOIN course_courses c ON s.course_id = c.id
            JOIN users u ON c.teacher_id = u.id
            JOIN spaces sp ON s.space_id = sp.id
            ORDER BY s.id ASC
            """
        ).fetchall()
        exc_rows = conn.execute("SELECT * FROM course_schedule_exceptions").fetchall()
        exceptions = [_row_to_dict(e) for e in exc_rows]

        booking_rows = []
        try:
            conn.execute("SAVEPOINT sp_all_booking_conflicts")
            booking_rows = conn.execute(
                """
                SELECT br.id, br.space_id, br.usage_date, br.start_time, br.end_time, br.status,
                       br.purpose_detail, u.name AS borrower_name, sp.code AS space_code
                FROM booking_requests br
                JOIN users u ON br.user_id = u.id
                LEFT JOIN spaces sp ON br.space_id = sp.id
                WHERE br.request_type = 'space_and_items'
                  AND br.status IN ('pending', 'approved', 'checked_out')
                """
            ).fetchall()
            conn.execute("RELEASE SAVEPOINT sp_all_booking_conflicts")
        except Exception:
            conn.execute("ROLLBACK TO SAVEPOINT sp_all_booking_conflicts")

    schedules = [_row_to_dict(r) for r in rows]
    all_occurrences = []
    for sc in schedules:
        for occ in _expand_schedule_occurrences(sc, exceptions):
            all_occurrences.append({
                **occ,
                "course_name": sc["course_name"],
                "teacher_id": sc["teacher_id"],
                "teacher_name": sc["teacher_name"],
                "space_code": sc["space_code"],
                "space_name": sc["space_name"],
                "schedule_type": sc["schedule_type"],
            })

    conflicts = []
    n = len(all_occurrences)
    for i in range(n):
        a = all_occurrences[i]
        for j in range(i + 1, n):
            b = all_occurrences[j]
            if a["schedule_id"] == b["schedule_id"]:
                continue
            if a["space_id"] == b["space_id"] and a["date"] == b["date"]:
                if _time_overlaps(a["start_time"], a["end_time"], b["start_time"], b["end_time"]):
                    if user["role"] == "teacher" and a["teacher_id"] != user["id"] and b["teacher_id"] != user["id"]:
                        continue
                    conflicts.append({
                        "conflict_type": "course_vs_course",
                        "severity": "hard" if ("approved" in (a["status"], b["status"])) else "pending_overlap",
                        "date": a["date"],
                        "space_id": a["space_id"],
                        "space_code": a["space_code"],
                        "item_a": a,
                        "item_b": b,
                    })

    bookings = [_row_to_dict(br) for br in booking_rows]
    for a in all_occurrences:
        if user["role"] == "teacher" and a["teacher_id"] != user["id"]:
            continue
        for bk in bookings:
            bk_date = bk["usage_date"].isoformat() if isinstance(bk.get("usage_date"), date) else str(bk.get("usage_date"))
            bk_start = str(bk["start_time"])[:5]
            bk_end = str(bk["end_time"])[:5]
            if a["space_id"] == bk["space_id"] and a["date"] == bk_date:
                if _time_overlaps(a["start_time"], a["end_time"], bk_start, bk_end):
                    conflicts.append({
                        "conflict_type": "course_vs_booking",
                        "severity": "hard" if bk["status"] in ("approved", "checked_out") else "pending_overlap",
                        "date": a["date"],
                        "space_id": a["space_id"],
                        "space_code": a["space_code"],
                        "item_a": a,
                        "item_b": {
                            "source": "booking",
                            "booking_id": bk["id"],
                            "course_name": f"借用申請 #{bk['id']}（{bk['purpose_detail']}）",
                            "teacher_name": bk["borrower_name"],
                            "start_time": bk_start,
                            "end_time": bk_end,
                            "status": bk["status"],
                        },
                    })

    conflicts.sort(key=lambda x: (x["date"], x["item_a"]["start_time"]))
    return {"conflicts": conflicts}


@router.get("/schedules")
def list_schedules(
    request: Request,
    week_start: Optional[str] = Query(None),
    user: dict = Depends(check_login),
):
    start_filter = _parse_date(week_start, "week_start") if week_start else None
    end_filter = (start_filter + timedelta(days=6)) if start_filter else None

    with get_connection() as conn:
        if user["role"] == "admin":
            rows = conn.execute(
                """
                SELECT s.*, c.course_name, c.teacher_id,
                       u.name AS teacher_name, sp.code AS space_code, sp.name AS space_name
                FROM course_schedules s
                JOIN course_courses c ON s.course_id = c.id
                JOIN users u ON c.teacher_id = u.id
                JOIN spaces sp ON s.space_id = sp.id
                ORDER BY s.id DESC
                """
            ).fetchall()
        elif user["role"] == "teacher":
            rows = conn.execute(
                """
                SELECT s.*, c.course_name, c.teacher_id,
                       u.name AS teacher_name, sp.code AS space_code, sp.name AS space_name
                FROM course_schedules s
                JOIN course_courses c ON s.course_id = c.id
                JOIN users u ON c.teacher_id = u.id
                JOIN spaces sp ON s.space_id = sp.id
                WHERE c.teacher_id = %s
                ORDER BY s.id DESC
                """,
                (user["id"],),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT s.*, c.course_name, c.teacher_id,
                       u.name AS teacher_name, sp.code AS space_code, sp.name AS space_name
                FROM course_schedules s
                JOIN course_courses c ON s.course_id = c.id
                JOIN users u ON c.teacher_id = u.id
                JOIN spaces sp ON s.space_id = sp.id
                WHERE s.status = 'approved'
                ORDER BY s.id DESC
                """
            ).fetchall()

        exc_rows = conn.execute("SELECT * FROM course_schedule_exceptions").fetchall()
        exceptions = [_row_to_dict(e) for e in exc_rows]

    schedules = [_row_to_dict(r) for r in rows]
    expanded_events = []
    for sc in schedules:
        occs = _expand_schedule_occurrences(sc, exceptions)
        for occ in occs:
            occ_date = date.fromisoformat(occ["date"])
            if start_filter and end_filter:
                if not (start_filter <= occ_date <= end_filter):
                    continue
            expanded_events.append({
                **occ,
                "course_name": sc["course_name"],
                "teacher_id": sc["teacher_id"],
                "teacher_name": sc["teacher_name"],
                "space_code": sc["space_code"],
                "space_name": sc["space_name"],
                "schedule_type": sc["schedule_type"],
            })

    expanded_events.sort(key=lambda x: (x["date"], x["start_time"]))
    return {"schedules": schedules, "events": expanded_events, "exceptions": exceptions}


@router.post("/schedules")
def create_schedule(
    request: Request,
    course_id: int = Form(...),
    space_id: int = Form(...),
    schedule_type: str = Form(...),
    start_time: str = Form(...),
    end_time: str = Form(...),
    usage_date: Optional[str] = Form(None),
    start_date: Optional[str] = Form(None),
    end_date: Optional[str] = Form(None),
    weekday: Optional[int] = Form(None),
    status: str = Form("pending"),
    user: dict = Depends(check_login),
):
    _require_roles(user, "teacher", "admin")
    stype = (schedule_type or "").strip()
    if stype not in ("single", "weekly"):
        raise HTTPException(status_code=400, detail="schedule_type 須為 'single' 或 'weekly'")

    s_time = _parse_hhmm(start_time, "start_time")
    e_time = _parse_hhmm(end_time, "end_time")
    if not (s_time < e_time):
        raise HTTPException(status_code=400, detail="開始時間（start_time）須早於結束時間（end_time）")

    target_status = (status or "pending").strip()
    if user["role"] != "admin":
        target_status = "pending"
    elif target_status not in ("pending", "approved"):
        raise HTTPException(status_code=400, detail="status 須為 'pending' 或 'approved'")

    u_date = _parse_date(usage_date, "usage_date")
    st_date = _parse_date(start_date, "start_date")
    en_date = _parse_date(end_date, "end_date")

    _validate_dates(stype, u_date, st_date, en_date, weekday)
    with get_connection() as conn:
        c_row = conn.execute("SELECT id, teacher_id FROM course_courses WHERE id = %s FOR SHARE", (course_id,)).fetchone()
        if not c_row:
            raise HTTPException(status_code=404, detail="找不到指定的課程（course_id）")
        c_dict = _row_to_dict(c_row)
        if user["role"] == "teacher" and c_dict["teacher_id"] != user["id"]:
            raise HTTPException(status_code=403, detail="無權限為其他教師的課程新增排課")

        temp_schedule = {
            "id": -1,
            "course_id": course_id,
            "space_id": space_id,
            "schedule_type": stype,
            "usage_date": u_date,
            "start_date": st_date,
            "end_date": en_date,
            "weekday": int(weekday) if weekday else None,
            "start_time": s_time,
            "end_time": e_time,
            "status": target_status,
        }
        conflict_info = _check_conflicts(conn, temp_schedule, [])

        created = conn.execute(
            """
            INSERT INTO course_schedules (
                course_id, space_id, schedule_type, usage_date,
                start_date, end_date, weekday, start_time, end_time,
                status, created_by
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                course_id,
                space_id,
                stype,
                u_date.isoformat() if u_date else None,
                st_date.isoformat() if st_date else None,
                en_date.isoformat() if en_date else None,
                int(weekday) if weekday else None,
                s_time,
                e_time,
                target_status,
                user["id"],
            ),
        ).fetchone()

    return {
        "schedule": _row_to_dict(created),
        "conflicts": conflict_info,
    }


@router.put("/schedules/{schedule_id}")
def update_schedule(
    schedule_id: int,
    request: Request,
    space_id: Optional[int] = Form(None),
    start_time: Optional[str] = Form(None),
    end_time: Optional[str] = Form(None),
    usage_date: Optional[str] = Form(None),
    start_date: Optional[str] = Form(None),
    end_date: Optional[str] = Form(None),
    weekday: Optional[int] = Form(None),
    status: Optional[str] = Form(None),
    user: dict = Depends(check_login),
):
    _require_roles(user, "teacher", "admin")
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT s.*, c.teacher_id
            FROM course_schedules s
            JOIN course_courses c ON s.course_id = c.id
            WHERE s.id = %s FOR UPDATE OF s
            """,
            (schedule_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到指定的排課紀錄")
        existing = _row_to_dict(row)

        if user["role"] == "teacher":
            if existing["teacher_id"] != user["id"]:
                raise HTTPException(status_code=403, detail="無權限修改其他教師的排課")
            if existing["status"] == "approved":
                raise HTTPException(status_code=403, detail="已正式排定的課程僅可由管理員調整")
            if status and status != "pending":
                raise HTTPException(status_code=403, detail="教師無法將排課狀態設為已核准（approved）")

        new_space_id = space_id if space_id is not None else existing["space_id"]
        new_start = _parse_hhmm(start_time, "start_time") if start_time else str(existing["start_time"])[:5]
        new_end = _parse_hhmm(end_time, "end_time") if end_time else str(existing["end_time"])[:5]
        if not (new_start < new_end):
            raise HTTPException(status_code=400, detail="開始時間（start_time）須早於結束時間（end_time）")

        new_u_date = _parse_date(usage_date, "usage_date") if usage_date is not None else existing["usage_date"]
        new_st_date = _parse_date(start_date, "start_date") if start_date is not None else existing["start_date"]
        new_en_date = _parse_date(end_date, "end_date") if end_date is not None else existing["end_date"]
        new_weekday = weekday if weekday is not None else existing["weekday"]
        new_status = (status or existing["status"]).strip()
        if new_status not in ("pending", "approved"):
            raise HTTPException(status_code=400, detail="status 須為 'pending' 或 'approved'")

        _validate_dates(existing["schedule_type"], new_u_date, new_st_date, new_en_date, new_weekday,
                        ongoing=existing["status"] == "approved" and new_st_date == existing["start_date"])
        exc_rows = conn.execute(
            "SELECT * FROM course_schedule_exceptions WHERE schedule_id = %s",
            (schedule_id,),
        ).fetchall()
        temp_schedule = {
            **existing,
            "space_id": new_space_id,
            "usage_date": new_u_date,
            "start_date": new_st_date,
            "end_date": new_en_date,
            "weekday": new_weekday,
            "start_time": new_start,
            "end_time": new_end,
            "status": new_status,
        }
        conflict_info = _check_conflicts(conn, temp_schedule, exc_rows)

        updated = conn.execute(
            """
            UPDATE course_schedules
            SET space_id = %s,
                usage_date = %s,
                start_date = %s,
                end_date = %s,
                weekday = %s,
                start_time = %s,
                end_time = %s,
                status = %s
            WHERE id = %s
            RETURNING *
            """,
            (
                new_space_id,
                new_u_date.isoformat() if isinstance(new_u_date, date) else new_u_date,
                new_st_date.isoformat() if isinstance(new_st_date, date) else new_st_date,
                new_en_date.isoformat() if isinstance(new_en_date, date) else new_en_date,
                new_weekday,
                new_start,
                new_end,
                new_status,
                schedule_id,
            ),
        ).fetchone()

    return {"schedule": _row_to_dict(updated), "conflicts": conflict_info}


@router.delete("/schedules/{schedule_id}")
def delete_schedule(
    schedule_id: int,
    request: Request,
    user: dict = Depends(check_login),
):
    _require_roles(user, "teacher", "admin")
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT s.id, s.status, c.teacher_id
            FROM course_schedules s
            JOIN course_courses c ON s.course_id = c.id
            WHERE s.id = %s FOR UPDATE OF s
            """,
            (schedule_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到指定的排課紀錄")
        sc = _row_to_dict(row)

        if user["role"] == "teacher":
            if sc["teacher_id"] != user["id"]:
                raise HTTPException(status_code=403, detail="無權限刪除其他教師的排課")
            if sc["status"] == "approved":
                raise HTTPException(status_code=403, detail="已正式排定的課程僅可由管理員刪除")

        conn.execute("DELETE FROM course_schedules WHERE id = %s", (schedule_id,))

    return {"deleted": True, "id": schedule_id}


@router.post("/schedules/{schedule_id}/exceptions")
def create_schedule_exception(
    schedule_id: int,
    request: Request,
    original_date: str = Form(...),
    action: str = Form(...),
    new_date: Optional[str] = Form(None),
    new_space_id: Optional[int] = Form(None),
    new_start_time: Optional[str] = Form(None),
    new_end_time: Optional[str] = Form(None),
    user: dict = Depends(check_login),
):
    _require_roles(user, "admin")
    """針對特定單週進行調整（取消 cancel 或調移 move），不影響其他週次。"""
    orig_d = _parse_date(original_date, "original_date")
    act = (action or "").strip()
    if act not in ("cancel", "move"):
        raise HTTPException(status_code=400, detail="action 須為 'cancel' 或 'move'")

    with get_connection() as conn:
        sc_row = conn.execute("SELECT * FROM course_schedules WHERE id = %s FOR UPDATE", (schedule_id,)).fetchone()
        if not sc_row:
            raise HTTPException(status_code=404, detail="找不到所屬的主排課紀錄")
        sc = _row_to_dict(sc_row)

        target_new_d = orig_d
        target_space = sc["space_id"]
        target_start = str(sc["start_time"])[:5]
        target_end = str(sc["end_time"])[:5]

        changes = conn.execute(
            "SELECT * FROM course_schedule_exceptions WHERE schedule_id=%s ORDER BY id ASC",
            (schedule_id,),
        ).fetchall()
        existing_move = None
        if orig_d:
            for ex in reversed(changes):
                if ex["action"] == "move" and str(ex["new_date"]) == str(orig_d):
                    existing_move = ex
                    break

        if act == "move":
            target_new_d = _parse_date(new_date, "new_date") or orig_d
            target_space = new_space_id if new_space_id is not None else (
                existing_move["new_space_id"] if existing_move and existing_move.get("new_space_id") else sc["space_id"]
            )
            target_start = _parse_hhmm(new_start_time, "new_start_time") if new_start_time else str(sc["start_time"])[:5]
            target_end = _parse_hhmm(new_end_time, "new_end_time") if new_end_time else str(sc["end_time"])[:5]
            if not (target_start < target_end):
                raise HTTPException(status_code=400, detail="新開始時間（new_start_time）須早於新結束時間（new_end_time）")

            _validate_dates("single", target_new_d, None, None, None)

            if existing_move:
                simulated = [ex for ex in changes if ex["id"] != existing_move["id"]]
                simulated.append(dict(
                    schedule_id=schedule_id,
                    original_date=existing_move["original_date"],
                    action="move",
                    new_date=target_new_d,
                    new_space_id=target_space,
                    new_start_time=target_start,
                    new_end_time=target_end,
                ))
                _check_conflicts(conn, sc, simulated)
                updated_exc = conn.execute(
                    """
                    UPDATE course_schedule_exceptions
                    SET new_date = %s, new_space_id = %s, new_start_time = %s, new_end_time = %s
                    WHERE id = %s
                    RETURNING *
                    """,
                    (
                        target_new_d.isoformat(),
                        target_space,
                        target_start,
                        target_end,
                        existing_move["id"],
                    ),
                ).fetchone()
                return {"exception": _row_to_dict(updated_exc)}

            if not orig_d or not any(e["date"] == str(orig_d) and not e["is_exception"]
                                     for e in _expand_schedule_occurrences(sc, changes)):
                raise HTTPException(400, "原上課日不存在或已調整")
            changes.append(dict(schedule_id=schedule_id, original_date=orig_d, action="move",
                                new_date=target_new_d, new_space_id=target_space,
                                new_start_time=target_start, new_end_time=target_end))
            _check_conflicts(conn, sc, changes)
        elif act == "cancel" and existing_move:
            updated_exc = conn.execute(
                """
                UPDATE course_schedule_exceptions
                SET action = 'cancel', new_date = NULL, new_space_id = NULL,
                    new_start_time = NULL, new_end_time = NULL
                WHERE id = %s
                RETURNING *
                """,
                (existing_move["id"],),
            ).fetchone()
            return {"exception": _row_to_dict(updated_exc)}

        created = conn.execute(
            """
            INSERT INTO course_schedule_exceptions (
                schedule_id, original_date, action,
                new_date, new_space_id, new_start_time, new_end_time
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                schedule_id,
                orig_d.isoformat(),
                act,
                target_new_d.isoformat() if act == "move" else None,
                target_space if act == "move" else None,
                target_start if act == "move" else None,
                target_end if act == "move" else None,
            ),
        ).fetchone()

    return {"exception": _row_to_dict(created)}


@router.get("/delegated-requests")
def list_delegated_requests(request: Request, user: dict = Depends(check_login)):
    with get_connection() as conn:
        if user["role"] == "admin":
            rows = conn.execute(
                """
                SELECT r.*,
                       req_u.name AS requested_by_name,
                       t_u.name AS teacher_name,
                       sp.code AS space_code, sp.name AS space_name
                FROM course_delegated_requests r
                JOIN users req_u ON r.requested_by_user_id = req_u.id
                JOIN users t_u ON r.teacher_id = t_u.id
                LEFT JOIN spaces sp ON r.space_id = sp.id
                ORDER BY r.id DESC
                """
            ).fetchall()
        elif user["role"] == "teacher":
            rows = conn.execute(
                """
                SELECT r.*,
                       req_u.name AS requested_by_name,
                       t_u.name AS teacher_name,
                       sp.code AS space_code, sp.name AS space_name
                FROM course_delegated_requests r
                JOIN users req_u ON r.requested_by_user_id = req_u.id
                JOIN users t_u ON r.teacher_id = t_u.id
                LEFT JOIN spaces sp ON r.space_id = sp.id
                WHERE r.teacher_id = %s OR r.requested_by_user_id = %s
                ORDER BY r.id DESC
                """,
                (user["id"], user["id"]),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT r.*,
                       req_u.name AS requested_by_name,
                       t_u.name AS teacher_name,
                       sp.code AS space_code, sp.name AS space_name
                FROM course_delegated_requests r
                JOIN users req_u ON r.requested_by_user_id = req_u.id
                JOIN users t_u ON r.teacher_id = t_u.id
                LEFT JOIN spaces sp ON r.space_id = sp.id
                WHERE r.requested_by_user_id = %s
                ORDER BY r.id DESC
                """,
                (user["id"],),
            ).fetchall()
    return {"requests": [_row_to_dict(r) for r in rows]}


@router.post("/delegated-requests")
def create_delegated_request(
    request: Request,
    teacher_id: int = Form(...),
    course_name: str = Form(...),
    purpose: str = Form(...),
    schedule_type: str = Form("single"),
    start_time: str = Form(...),
    end_time: str = Form(...),
    space_id: Optional[int] = Form(None),
    usage_date: Optional[str] = Form(None),
    start_date: Optional[str] = Form(None),
    end_date: Optional[str] = Form(None),
    weekday: Optional[int] = Form(None),
    user: dict = Depends(check_login),
):
    """學生（或已登入使用者）代教師提出正式課程排課需求。"""
    cname = (course_name or "").strip()
    purp = (purpose or "").strip()
    if not cname or not purp:
        raise HTTPException(status_code=400, detail="請填寫課程名稱（course_name）與用途說明（purpose）")

    stype = (schedule_type or "single").strip()
    if stype not in ("single", "weekly"):
        raise HTTPException(status_code=400, detail="schedule_type 須為 'single' 或 'weekly'")

    s_time = _parse_hhmm(start_time, "start_time")
    e_time = _parse_hhmm(end_time, "end_time")
    if not (s_time < e_time):
        raise HTTPException(status_code=400, detail="開始時間（start_time）須早於結束時間（end_time）")

    u_date = _parse_date(usage_date, "usage_date")
    st_date = _parse_date(start_date, "start_date")
    en_date = _parse_date(end_date, "end_date")

    with get_connection() as conn:
        t_row = conn.execute("SELECT id, role FROM users WHERE id = %s", (teacher_id,)).fetchone()
        if not t_row:
            raise HTTPException(status_code=404, detail="找不到指定的委託教師")

        _validate_dates(stype, u_date, st_date, en_date, weekday)
        if space_id is not None:
            _lock_room(conn, space_id)

        created = conn.execute(
            """
            INSERT INTO course_delegated_requests (
                requested_by_user_id, teacher_id, course_name, purpose,
                schedule_type, space_id, usage_date, start_date, end_date,
                weekday, start_time, end_time, status
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending')
            RETURNING *
            """,
            (
                user["id"],
                teacher_id,
                cname,
                purp,
                stype,
                space_id,
                u_date.isoformat() if u_date else None,
                st_date.isoformat() if st_date else None,
                en_date.isoformat() if en_date else None,
                int(weekday) if weekday else None,
                s_time,
                e_time,
            ),
        ).fetchone()

    return {"request": _row_to_dict(created)}


@router.post("/delegated-requests/{req_id}/decide")
def decide_delegated_request(
    req_id: int,
    request: Request,
    decision: str = Form(...),
    space_id: Optional[int] = Form(None),
    user: dict = Depends(check_login),
):
    _require_roles(user, "teacher", "admin")
    """由指定教師或管理員確認／退回代提排課需求（確認後會建立待協調／待核定的排課紀錄）。"""
    act = (decision or "").strip()
    if act not in ("confirm", "reject"):
        raise HTTPException(status_code=400, detail="decision 須為 'confirm' 或 'reject'")

    with get_connection() as conn:
        row = conn.execute("SELECT * FROM course_delegated_requests WHERE id = %s FOR UPDATE", (req_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到指定的代提排課申請")
        deleg = _row_to_dict(row)

        if user["role"] == "teacher" and deleg["teacher_id"] != user["id"]:
            raise HTTPException(status_code=403, detail="僅限指定教師或管理員處理此代提申請")

        if deleg["status"] != "pending":
            raise HTTPException(409, "此代提申請已處理")
        new_status = "confirmed" if act == "confirm" else "rejected"
        created_schedule = None

        if act == "confirm":
            chosen_space = space_id or deleg["space_id"]
            if not chosen_space:
                raise HTTPException(status_code=400, detail="確認代提申請時須指定空間（space_id）")

            _validate_dates(deleg["schedule_type"], deleg["usage_date"], deleg["start_date"],
                            deleg["end_date"], deleg["weekday"])
            _lock_room(conn, chosen_space)
            course_row = conn.execute(
                """
                INSERT INTO course_courses (course_name, teacher_id, description)
                VALUES (%s, %s, %s)
                RETURNING *
                """,
                (deleg["course_name"], deleg["teacher_id"], f"代提排課：{deleg['purpose']}"),
            ).fetchone()
            c_dict = _row_to_dict(course_row)

            sched_row = conn.execute(
                """
                INSERT INTO course_schedules (
                    course_id, space_id, schedule_type, usage_date,
                    start_date, end_date, weekday, start_time, end_time,
                    status, created_by
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending', %s)
                RETURNING *
                """,
                (
                    c_dict["id"],
                    chosen_space,
                    deleg["schedule_type"],
                    deleg["usage_date"],
                    deleg["start_date"],
                    deleg["end_date"],
                    deleg["weekday"],
                    deleg["start_time"],
                    deleg["end_time"],
                    user["id"],
                ),
            ).fetchone()
            created_schedule = _row_to_dict(sched_row)

        updated = conn.execute(
            """
            UPDATE course_delegated_requests
            SET status = %s, handled_by = %s
            WHERE id = %s
            RETURNING *
            """,
            (new_status, user["id"], req_id),
        ).fetchone()

    return {
        "request": _row_to_dict(updated),
        "created_schedule": created_schedule,
    }