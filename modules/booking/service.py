# ==========================================================
# modules/booking/service.py
# 功能：空間/物品預約借用模組的核心業務邏輯、時間驗證與並行控制
# ==========================================================

import json
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException

TAIPEI_TZ = ZoneInfo("Asia/Taipei")
MIN_BOOKING_TIME = time(8, 0)
MAX_BOOKING_TIME = time(22, 0)

VALID_REQUEST_TYPES = {"space_and_items", "items_only"}
VALID_PURPOSE_TYPES = {"meeting", "lecture", "seminar", "item_only", "other"}
OCCUPYING_STATUSES = ("approved", "checked_out")
USER_ACTIVE_STATUSES = ("pending", "approved", "checked_out")
DEPARTMENT_SPACE_CODES = {"203", "204", "441", "443"}


def is_department_space(code: str | None) -> bool:
    """檢查是否為資管系管轄、開放於本系統申請借用的教室。"""
    return (code or "").strip() in DEPARTMENT_SPACE_CODES


def now_taipei() -> datetime:
    """回傳台北時區的目前本地時間（無 tzinfo，對應 PostgreSQL TIMESTAMP(0)）。"""
    return datetime.now(TAIPEI_TZ).replace(tzinfo=None, microsecond=0)


def parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value.strip())
    except (ValueError, AttributeError) as err:
        raise HTTPException(status_code=400, detail="日期格式錯誤，請使用 YYYY-MM-DD") from err


def parse_time(value: str) -> time:
    try:
        parts = value.strip().split(":")
        if len(parts) not in (2, 3):
            raise ValueError
        hour, minute = int(parts[0]), int(parts[1])
        second = int(parts[2]) if len(parts) == 3 else 0
        return time(hour, minute, second)
    except (ValueError, AttributeError) as err:
        raise HTTPException(status_code=400, detail="時間格式錯誤，請使用 HH:MM（24 小時制）") from err


def validate_booking_datetime(usage_date_str: str, start_time_str: str, end_time_str: str) -> tuple[date, time, time]:
    """驗證預約日期與時段：08:00–22:00、半小時為單位、不可預約過去時間。"""
    usage_date = parse_date(usage_date_str)
    start_time = parse_time(start_time_str)
    end_time = parse_time(end_time_str)

    if start_time.second != 0 or end_time.second != 0:
        raise HTTPException(status_code=400, detail="時間須以半小時（00 或 30 分）為單位")
    if start_time.minute not in (0, 30) or end_time.minute not in (0, 30):
        raise HTTPException(status_code=400, detail="時間須以半小時（00 或 30 分）為單位")
    if start_time < MIN_BOOKING_TIME or end_time > MAX_BOOKING_TIME:
        raise HTTPException(status_code=400, detail="開放預約時間為 08:00 至 22:00")
    if start_time >= end_time:
        raise HTTPException(status_code=400, detail="結束時間必須晚於開始時間")

    start_dt = datetime.combine(usage_date, start_time)
    if start_dt < now_taipei():
        raise HTTPException(status_code=400, detail="不可預約過去的日期或時間")

    return usage_date, start_time, end_time


def ensure_active_user(conn, user_id: int) -> dict:
    """從資料庫即時確認使用者狀態為 active，避免沿用過期 Session。"""
    row = conn.execute(
        "SELECT id, username, name, role, status FROM users WHERE id = %s",
        (user_id,),
    ).fetchone()
    if not row or row["status"] != "active":
        raise HTTPException(status_code=403, detail="帳號尚未啟用或已被停權，無法執行此操作")
    return row


def parse_items_json(items_json: str) -> list[dict]:
    """解析前端傳入的物品清單 JSON：[{'item_id': int, 'qty': int}]。"""
    if not items_json or not items_json.strip():
        return []
    try:
        raw = json.loads(items_json)
    except json.JSONDecodeError as err:
        raise HTTPException(status_code=400, detail="物品清單格式錯誤") from err

    if not isinstance(raw, list):
        raise HTTPException(status_code=400, detail="物品清單必須為陣列")

    merged: dict[int, int] = {}
    for entry in raw:
        if not isinstance(entry, dict):
            raise HTTPException(status_code=400, detail="物品項目格式錯誤")
        try:
            item_id = int(entry["item_id"])
            qty = int(entry["qty"])
        except (KeyError, TypeError, ValueError) as err:
            raise HTTPException(status_code=400, detail="物品 ID 與數量必須為整數") from err
        if qty <= 0:
            raise HTTPException(status_code=400, detail="借用數量必須大於 0")
        merged[item_id] = merged.get(item_id, 0) + qty

    return [{"item_id": k, "qty": v} for k, v in sorted(merged.items())]


def _to_date(val) -> date | None:
    if val is None:
        return None
    if isinstance(val, date):
        return val
    return date.fromisoformat(str(val)[:10])


def get_approved_course_occurrences(
    conn,
    start_date: date,
    end_date: date,
    space_id: int | None = None,
) -> list[dict]:
    """展開 Course 模組中已正式排定（status='approved'）的單次／每週課程與單週例外。"""
    if not has_table(conn, "course_schedules") or not has_table(conn, "course_courses"):
        return []

    rows = conn.execute(
        """
        SELECT cs.id, cs.course_id, cs.space_id, cs.schedule_type,
               cs.usage_date, cs.start_date, cs.end_date, cs.weekday,
               cs.start_time, cs.end_time, cs.status,
               cc.course_name, u.name AS teacher_name
        FROM course_schedules cs
        JOIN course_courses cc ON cc.id = cs.course_id
        JOIN users u ON u.id = cc.teacher_id
        WHERE cs.status = 'approved'
        """
    ).fetchall()

    if not rows:
        return []

    exc_by_sched_date: dict[tuple[int, str], list[dict]] = {}
    if has_table(conn, "course_schedule_exceptions"):
        exc_rows = conn.execute("SELECT * FROM course_schedule_exceptions").fetchall()
        for ex in exc_rows:
            orig_d = _to_date(ex["original_date"])
            if orig_d:
                exc_by_sched_date.setdefault((ex["schedule_id"], orig_d.isoformat()), []).append(ex)

    occurrences: list[dict] = []
    for sc in rows:
        sched_id = sc["id"]
        base_space_id = sc["space_id"]
        base_start = str(sc["start_time"])[:5]
        base_end = str(sc["end_time"])[:5]
        raw_dates: list[date] = []

        if sc["schedule_type"] == "single":
            d = _to_date(sc.get("usage_date"))
            if d:
                raw_dates.append(d)
        elif sc["schedule_type"] == "weekly":
            s_d = _to_date(sc.get("start_date"))
            e_d = _to_date(sc.get("end_date"))
            if s_d and e_d and sc.get("weekday"):
                target_wd = int(sc["weekday"])
                cur = s_d
                while cur <= e_d:
                    if cur.isoweekday() == target_wd:
                        raw_dates.append(cur)
                    cur += timedelta(days=1)

        for d in raw_dates:
            d_iso = d.isoformat()
            matched_exs = exc_by_sched_date.get((sched_id, d_iso), [])
            if not matched_exs:
                eff_date = d
                eff_space_id = base_space_id
                eff_start = base_start
                eff_end = base_end
                if start_date <= eff_date <= end_date and (space_id is None or eff_space_id == space_id):
                    occurrences.append({
                        "source": "course",
                        "id": sched_id,
                        "space_id": eff_space_id,
                        "usage_date": eff_date.isoformat(),
                        "start_time": eff_start,
                        "end_time": eff_end,
                        "status": "course_approved",
                        "course_name": sc["course_name"],
                        "teacher_name": sc["teacher_name"],
                        "applicant_name": f"{sc['teacher_name']}（正式課程）",
                        "purpose_type": "course",
                        "purpose_detail": f"課程：{sc['course_name']}",
                        "is_exception": False,
                    })
                continue

            for ex in matched_exs:
                if ex["action"] == "cancel":
                    continue
                if ex["action"] == "move":
                    new_d = _to_date(ex.get("new_date"))
                    if not new_d:
                        continue
                    eff_space_id = ex["new_space_id"] or base_space_id
                    eff_start = str(ex["new_start_time"])[:5] if ex.get("new_start_time") else base_start
                    eff_end = str(ex["new_end_time"])[:5] if ex.get("new_end_time") else base_end
                    if start_date <= new_d <= end_date and (space_id is None or eff_space_id == space_id):
                        occurrences.append({
                            "source": "course",
                            "id": sched_id,
                            "space_id": eff_space_id,
                            "usage_date": new_d.isoformat(),
                            "start_time": eff_start,
                            "end_time": eff_end,
                            "status": "course_approved",
                            "course_name": sc["course_name"],
                            "teacher_name": sc["teacher_name"],
                            "applicant_name": f"{sc['teacher_name']}（調課）",
                            "purpose_type": "course",
                            "purpose_detail": f"課程：{sc['course_name']}",
                            "is_exception": True,
                        })

    return occurrences


def check_course_conflicts(conn, space_id: int, usage_date: date, start_time: time, end_time: time) -> list[dict]:
    """檢查指定教室與時段是否與 Course 模組已正式排定之課程（含單週例外）衝突。"""
    occurrences = get_approved_course_occurrences(conn, usage_date, usage_date, space_id=space_id)
    conflicts = []
    for occ in occurrences:
        occ_start = parse_time(occ["start_time"])
        occ_end = parse_time(occ["end_time"])
        if occ_start < end_time and start_time < occ_end:
            conflicts.append({
                "source": "course",
                "id": occ["id"],
                "status": "approved",
                "start_time": occ["start_time"],
                "end_time": occ["end_time"],
                "title": f"正式課程：{occ['course_name']}（{occ['teacher_name']}）",
            })
    return conflicts


def check_space_conflicts(
    conn,
    space_id: int,
    usage_date: date,
    start_time: time,
    end_time: time,
    exclude_booking_id: int | None = None,
) -> list[dict]:
    """檢查指定教室與時段是否與已核准/已借出之借用或正式課程衝突。"""
    params: list = [space_id, usage_date, end_time, start_time]
    exclude_sql = ""
    if exclude_booking_id is not None:
        exclude_sql = " AND br.id <> %s"
        params.append(exclude_booking_id)

    rows = conn.execute(
        f"""
        SELECT br.id, br.status, br.start_time, br.end_time, br.purpose_detail,
               u.name AS applicant_name
        FROM booking_requests br
        JOIN users u ON u.id = br.user_id
        WHERE br.space_id = %s
          AND br.usage_date = %s
          AND br.status = ANY(%s)
          AND br.start_time < %s
          AND %s < br.end_time
          {exclude_sql}
        ORDER BY br.start_time
        """,
        (space_id, usage_date, list(OCCUPYING_STATUSES), end_time, start_time, *([exclude_booking_id] if exclude_booking_id is not None else [])),
    ).fetchall()

    conflicts = [
        {
            "source": "booking",
            "id": r["id"],
            "status": r["status"],
            "start_time": r["start_time"].strftime("%H:%M"),
            "end_time": r["end_time"].strftime("%H:%M"),
            "title": f"{r['applicant_name']}（{r['purpose_detail']}）" if r["purpose_detail"] else r["applicant_name"],
        }
        for r in rows
    ]
    conflicts.extend(check_course_conflicts(conn, space_id, usage_date, start_time, end_time))
    return conflicts


def get_item_availability(
    conn,
    usage_date: date,
    start_time: time,
    end_time: time,
    item_ids: list[int] | None = None,
    exclude_booking_id: int | None = None,
) -> dict[int, dict]:
    """計算指定日期與時段各物品的總量、已預留量（approved/checked_out）與剩餘可用量。"""
    if item_ids is not None and len(item_ids) == 0:
        return {}

    item_filter = "WHERE bi.id = ANY(%s)" if item_ids is not None else "WHERE bi.is_active = TRUE"
    item_params = (item_ids,) if item_ids is not None else ()
    items = conn.execute(
        f"""
        SELECT bi.id, bi.name, bi.item_type, bi.space_id, bi.total_quantity, bi.is_active
        FROM booking_items bi
        {item_filter}
        ORDER BY bi.item_type DESC, bi.id ASC
        """,
        item_params,
    ).fetchall()

    if not items:
        return {}

    target_ids = [item["id"] for item in items]
    exclude_sql = "AND br.id <> %s" if exclude_booking_id is not None else ""
    reserved_params: list = [target_ids, usage_date, list(OCCUPYING_STATUSES), end_time, start_time]
    if exclude_booking_id is not None:
        reserved_params.append(exclude_booking_id)

    reserved_rows = conn.execute(
        f"""
        SELECT bri.item_id, COALESCE(SUM(bri.requested_qty), 0) AS reserved_qty
        FROM booking_request_items bri
        JOIN booking_requests br ON br.id = bri.booking_id
        WHERE bri.item_id = ANY(%s)
          AND br.usage_date = %s
          AND br.status = ANY(%s)
          AND br.start_time < %s
          AND %s < br.end_time
          {exclude_sql}
        GROUP BY bri.item_id
        """,
        tuple(reserved_params),
    ).fetchall()
    reserved_map = {r["item_id"]: int(r["reserved_qty"]) for r in reserved_rows}

    result = {}
    for item in items:
        reserved = reserved_map.get(item["id"], 0)
        available = max(0, int(item["total_quantity"]) - reserved)
        result[item["id"]] = {
            "id": item["id"],
            "name": item["name"],
            "item_type": item["item_type"],
            "space_id": item["space_id"],
            "total_quantity": int(item["total_quantity"]),
            "reserved_quantity": reserved,
            "available_quantity": available,
            "is_active": item["is_active"],
        }
    return result


def serialize_booking_row(row: dict, items: list[dict] | None = None) -> dict:
    """將資料庫回傳的借用紀錄列轉為前端可用的 JSON 結構。"""
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "applicant_name": row.get("applicant_name", ""),
        "applicant_username": row.get("applicant_username", ""),
        "applicant_role": row.get("applicant_role", ""),
        "request_type": row["request_type"],
        "space_id": row["space_id"],
        "space_code": row.get("space_code"),
        "space_name": row.get("space_name"),
        "usage_date": row["usage_date"].isoformat(),
        "start_time": row["start_time"].strftime("%H:%M"),
        "end_time": row["end_time"].strftime("%H:%M"),
        "purpose_type": row["purpose_type"],
        "purpose_detail": row["purpose_detail"],
        "delegated_teacher_id": row["delegated_teacher_id"],
        "delegated_teacher_name": row.get("delegated_teacher_name"),
        "status": row["status"],
        "review_comment": row["review_comment"] or "",
        "reviewed_by_name": row.get("reviewed_by_name"),
        "reviewed_at": row["reviewed_at"].strftime("%Y-%m-%d %H:%M:%S") if row["reviewed_at"] else None,
        "checked_out_at": row["checked_out_at"].strftime("%Y-%m-%d %H:%M:%S") if row["checked_out_at"] else None,
        "returned_at": row["returned_at"].strftime("%Y-%m-%d %H:%M:%S") if row["returned_at"] else None,
        "has_issue": bool(row["has_issue"]),
        "issue_note": row["issue_note"] or "",
        "created_at": row["created_at"].strftime("%Y-%m-%d %H:%M:%S") if row["created_at"] else None,
        "items": items if items is not None else [],
    }


def fetch_bookings_with_items(conn, where_sql: str = "", params: tuple = (), order_sql: str = "ORDER BY br.created_at ASC, br.id ASC") -> list[dict]:
    """查詢借用紀錄並附加對應物品明細。"""
    rows = conn.execute(
        f"""
        SELECT br.*,
               u.name AS applicant_name,
               u.username AS applicant_username,
               u.role AS applicant_role,
               s.code AS space_code,
               s.name AS space_name,
               dt.name AS delegated_teacher_name,
               rv.name AS reviewed_by_name
        FROM booking_requests br
        JOIN users u ON u.id = br.user_id
        LEFT JOIN spaces s ON s.id = br.space_id
        LEFT JOIN users dt ON dt.id = br.delegated_teacher_id
        LEFT JOIN users rv ON rv.id = br.reviewed_by
        {where_sql}
        {order_sql}
        """,
        params,
    ).fetchall()

    if not rows:
        return []

    booking_ids = [r["id"] for r in rows]
    item_rows = conn.execute(
        """
        SELECT bri.*, bi.name AS item_name, bi.item_type, bi.total_quantity
        FROM booking_request_items bri
        JOIN booking_items bi ON bi.id = bri.item_id
        WHERE bri.booking_id = ANY(%s)
        ORDER BY bi.item_type DESC, bi.id ASC
        """,
        (booking_ids,),
    ).fetchall()

    items_by_booking: dict[int, list[dict]] = {}
    for ir in item_rows:
        items_by_booking.setdefault(ir["booking_id"], []).append({
            "item_id": ir["item_id"],
            "item_name": ir["item_name"],
            "item_type": ir["item_type"],
            "total_quantity": ir["total_quantity"],
            "requested_qty": ir["requested_qty"],
            "actual_checkout_qty": ir["actual_checkout_qty"],
            "actual_return_qty": ir["actual_return_qty"],
        })

    return [serialize_booking_row(r, items_by_booking.get(r["id"], [])) for r in rows]


def get_week_bounds(week_start_str: str | None) -> tuple[date, date]:
    """取得週一至週日的日期區間。未傳入時預設為本週。"""
    if week_start_str:
        start = parse_date(week_start_str)
    else:
        today = now_taipei().date()
        start = today - timedelta(days=today.weekday())
    return start, start + timedelta(days=6)


def has_table(conn, table_name: str) -> bool:
    """檢查指定資料表是否存在（用於跨模組相容查詢）。"""
    reg = conn.execute("SELECT to_regclass(%s) AS tbl", (f"public.{table_name}",)).fetchone()
    return bool(reg and reg["tbl"])


def list_active_spaces(conn) -> list[dict]:
    """查詢所有可檢視的啟用教室（含非本系教室），將資管系可借用教室排在最前面。"""
    dept_codes = sorted(DEPARTMENT_SPACE_CODES)
    if has_table(conn, "space_details"):
        has_floors = has_table(conn, "space_floors")
        floor_join = "LEFT JOIN space_floors f ON f.id = d.floor_id" if has_floors else ""
        floor_col = "COALESCE(f.name, '') AS floor" if has_floors else "'' AS floor"
        rows = conn.execute(
            f"""
            SELECT s.id,
                   s.code,
                   COALESCE(d.catalog_name, s.name) AS name,
                   COALESCE(d.catalog_capacity, s.capacity) AS capacity,
                   {floor_col},
                   COALESCE(d.equipment, '') AS equipment,
                   COALESCE(d.space_type, '') AS space_type
            FROM spaces s
            LEFT JOIN space_details d ON d.space_id = s.id
            {floor_join}
            WHERE COALESCE(d.is_active, TRUE) = TRUE
              AND NOT COALESCE(d.is_demo, FALSE)
            ORDER BY CASE WHEN s.code = ANY(%s) THEN 0 ELSE 1 END, s.code, s.id
            """,
            (dept_codes,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT id, code, name, capacity,
                   '' AS floor, '' AS equipment, '' AS space_type
            FROM spaces
            ORDER BY CASE WHEN code = ANY(%s) THEN 0 ELSE 1 END, code, id
            """,
            (dept_codes,),
        ).fetchall()

    for r in rows:
        r["is_department_managed"] = is_department_space(r["code"])
    return rows


def is_space_active(conn, space_id: int) -> bool:
    """確認教室存在且未被 Space 模組停用。"""
    if has_table(conn, "space_details"):
        row = conn.execute(
            """
            SELECT s.id
            FROM spaces s
            LEFT JOIN space_details d ON d.space_id = s.id
            WHERE s.id = %s
              AND COALESCE(d.is_active, TRUE) = TRUE
              AND NOT COALESCE(d.is_demo, FALSE)
            """,
            (space_id,),
        ).fetchone()
        return row is not None

    row = conn.execute("SELECT id FROM spaces WHERE id = %s", (space_id,)).fetchone()
    return row is not None

