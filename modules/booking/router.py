# ==========================================================
# modules/booking/router.py
# 功能：空間/物品預約借用模組的 FastAPI 路由（前綴 /api/booking）
# ==========================================================

import json
from datetime import timedelta

from fastapi import APIRouter, Form, HTTPException, Query, Request

from core.auth import check_login, check_role
from core.database import get_connection
from modules.booking.service import (
    OCCUPYING_STATUSES,
    USER_ACTIVE_STATUSES,
    VALID_PURPOSE_TYPES,
    VALID_REQUEST_TYPES,
    check_space_conflicts,
    ensure_active_user,
    fetch_bookings_with_items,
    get_approved_course_occurrences,
    get_item_availability,
    get_week_bounds,
    is_department_space,
    is_space_active,
    list_active_spaces,
    parse_date,
    parse_items_json,
    parse_time,
    validate_booking_datetime,
)

router = APIRouter(prefix="/api/booking", tags=["空間/物品預約借用模組"])


# ----------------------------------------------------------
# 1. 基礎資料與週曆查詢（需登入）
# ----------------------------------------------------------

@router.get("/spaces")
def list_spaces(request: Request):
    user = check_login(request)
    with get_connection() as conn:
        ensure_active_user(conn, user["id"])
        rows = list_active_spaces(conn)
    return {"spaces": rows}


@router.get("/items")
def list_active_items(request: Request):
    user = check_login(request)
    with get_connection() as conn:
        ensure_active_user(conn, user["id"])
        rows = conn.execute(
            """
            SELECT bi.id, bi.name, bi.item_type, bi.space_id, bi.total_quantity, s.code AS space_code
            FROM booking_items bi
            LEFT JOIN spaces s ON s.id = bi.space_id
            WHERE bi.is_active = TRUE
            ORDER BY bi.item_type DESC, bi.id ASC
            """
        ).fetchall()
    return {"items": rows}


@router.get("/teachers")
def list_teachers(request: Request):
    user = check_login(request)
    with get_connection() as conn:
        ensure_active_user(conn, user["id"])
        rows = conn.execute(
            """
            SELECT id, username, name
            FROM users
            WHERE role = 'teacher' AND status = 'active'
            ORDER BY id
            """
        ).fetchall()
    return {"teachers": rows}


@router.get("/weekly")
def get_weekly_schedule(
    request: Request,
    space_id: int = Query(...),
    week_start: str | None = Query(None),
):
    user = check_login(request)
    start_date, end_date = get_week_bounds(week_start)

    with get_connection() as conn:
        ensure_active_user(conn, user["id"])
        space = conn.execute(
            "SELECT id, code, name, capacity FROM spaces WHERE id = %s",
            (space_id,),
        ).fetchone()
        if not space:
            raise HTTPException(status_code=404, detail="找不到指定的教室")
        space["is_department_managed"] = is_department_space(space["code"])

        bookings = fetch_bookings_with_items(
            conn,
            where_sql="""
                WHERE br.space_id = %s
                  AND br.usage_date BETWEEN %s AND %s
                  AND br.status IN ('pending', 'approved', 'checked_out')
            """,
            params=(space_id, start_date, end_date),
            order_sql="ORDER BY br.usage_date ASC, br.start_time ASC, br.created_at ASC",
        )
        course_events = get_approved_course_occurrences(conn, start_date, end_date, space_id=space_id)
        bookings.extend(course_events)

    days = [
        (start_date + timedelta(days=i)).isoformat()
        for i in range(7)
    ]

    return {
        "space": space,
        "week_start": start_date.isoformat(),
        "week_end": end_date.isoformat(),
        "days": days,
        "bookings": bookings,
    }


@router.get("/daily")
def get_daily_schedule(
    request: Request,
    usage_date: str | None = Query(None),
):
    user = check_login(request)
    target_date = parse_date(usage_date) if usage_date else get_week_bounds(None)[0]
    if usage_date is None:
        from modules.booking.service import now_taipei
        target_date = now_taipei().date()

    with get_connection() as conn:
        ensure_active_user(conn, user["id"])
        spaces = list_active_spaces(conn)
        bookings = fetch_bookings_with_items(
            conn,
            where_sql="""
                WHERE br.request_type = 'space_and_items'
                  AND br.usage_date = %s
                  AND br.status IN ('pending', 'approved', 'checked_out')
            """,
            params=(target_date,),
            order_sql="ORDER BY br.space_id ASC, br.start_time ASC, br.created_at ASC",
        )
        course_events = get_approved_course_occurrences(conn, target_date, target_date)
        bookings.extend(course_events)

    return {
        "usage_date": target_date.isoformat(),
        "spaces": spaces,
        "bookings": bookings,
    }


@router.get("/availability/items")
def query_item_availability(
    request: Request,
    usage_date: str = Query(...),
    start_time: str = Query(...),
    end_time: str = Query(...),
):
    user = check_login(request)
    u_date = parse_date(usage_date)
    s_time = parse_time(start_time)
    e_time = parse_time(end_time)
    if s_time >= e_time:
        raise HTTPException(status_code=400, detail="結束時間必須晚於開始時間")

    with get_connection() as conn:
        ensure_active_user(conn, user["id"])
        availability = get_item_availability(conn, u_date, s_time, e_time)

    return {"items": list(availability.values())}


# ----------------------------------------------------------
# 2. 使用者借用申請與紀錄（需登入且 active）
# ----------------------------------------------------------

@router.post("/requests")
def create_booking_request(
    request: Request,
    request_type: str = Form("space_and_items"),
    space_id: int | None = Form(None),
    usage_date: str = Form(...),
    start_time: str = Form(...),
    end_time: str = Form(...),
    purpose_type: str = Form(...),
    purpose_detail: str = Form(""),
    delegated_teacher_id: int | None = Form(None),
    items_json: str = Form("[]"),
):
    user = check_login(request)
    if request_type not in VALID_REQUEST_TYPES:
        raise HTTPException(status_code=400, detail="無效的借用類型")
    if purpose_type not in VALID_PURPOSE_TYPES:
        raise HTTPException(status_code=400, detail="無效的用途類型")

    detail_clean = purpose_detail.strip()

    u_date, s_time, e_time = validate_booking_datetime(usage_date, start_time, end_time)
    items = parse_items_json(items_json)

    if request_type == "space_and_items" and space_id is None:
        raise HTTPException(status_code=400, detail="借用教室時必須選擇教室")
    if request_type == "items_only":
        space_id = None
        if not items:
            raise HTTPException(status_code=400, detail="僅借用物品/鑰匙時，至少需選擇一項物品")

    with get_connection() as conn:
        ensure_active_user(conn, user["id"])

        if space_id is not None:
            space = conn.execute("SELECT id, code FROM spaces WHERE id = %s FOR UPDATE", (space_id,)).fetchone()
            if not space:
                raise HTTPException(status_code=404, detail="找不到指定的教室")
            if not is_department_space(space["code"]):
                raise HTTPException(
                    status_code=403,
                    detail=f"「{space['code']}」非資管系管轄教室，僅供查看使用狀況；如需借用請向管院院辦或所屬系辦申請",
                )
            if not is_space_active(conn, space_id):
                raise HTTPException(status_code=400, detail="該教室目前已停用，無法申請借用")

            # 同一帳號對同一教室、重疊時段不可重複送出有效申請
            dup = conn.execute(
                """
                SELECT id FROM booking_requests
                WHERE user_id = %s
                  AND space_id = %s
                  AND usage_date = %s
                  AND status = ANY(%s)
                  AND start_time < %s
                  AND %s < end_time
                LIMIT 1
                """,
                (user["id"], space_id, u_date, list(USER_ACTIVE_STATUSES), e_time, s_time),
            ).fetchone()
            if dup:
                raise HTTPException(
                    status_code=409,
                    detail="您在此教室該時段已有待審核或已核准的借用申請，請勿重複送出",
                )

            conflicts = check_space_conflicts(conn, space_id, u_date, s_time, e_time)
            if conflicts:
                first = conflicts[0]
                raise HTTPException(409, f"此教室 {first['start_time']}–{first['end_time']} 已有正式課程或核准借用，請更換時段或教室")

        if delegated_teacher_id is not None:
            teacher = conn.execute(
                "SELECT id FROM users WHERE id = %s AND role = 'teacher' AND status = 'active'",
                (delegated_teacher_id,),
            ).fetchone()
            if not teacher:
                raise HTTPException(status_code=400, detail="指定的委託教師不存在或尚未啟用")

        if items:
            item_ids = [it["item_id"] for it in items]
            db_items = {
                r["id"]: r
                for r in conn.execute(
                    "SELECT id, name, total_quantity, is_active FROM booking_items WHERE id = ANY(%s)",
                    (item_ids,),
                ).fetchall()
            }
            for it in items:
                db_item = db_items.get(it["item_id"])
                if not db_item or not db_item["is_active"]:
                    raise HTTPException(status_code=400, detail="包含不存在或已停用的借用物品")
                if it["qty"] > db_item["total_quantity"]:
                    raise HTTPException(
                        status_code=400,
                        detail=f"「{db_item['name']}」申請數量超過館藏總量（{db_item['total_quantity']}）",
                    )

        inserted = conn.execute(
            """
            INSERT INTO booking_requests (
                user_id, request_type, space_id, usage_date, start_time, end_time,
                purpose_type, purpose_detail, delegated_teacher_id, status
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending')
            RETURNING id
            """,
            (
                user["id"], request_type, space_id, u_date, s_time, e_time,
                purpose_type, detail_clean, delegated_teacher_id,
            ),
        ).fetchone()

        for it in items:
            conn.execute(
                """
                INSERT INTO booking_request_items (booking_id, item_id, requested_qty)
                VALUES (%s, %s, %s)
                """,
                (inserted["id"], it["item_id"], it["qty"]),
            )

    return {"message": "借用申請已送出，請靜待管理員審核", "id": inserted["id"]}


@router.get("/requests/my")
def list_my_requests(request: Request):
    user = check_login(request)
    with get_connection() as conn:
        ensure_active_user(conn, user["id"])
        records = fetch_bookings_with_items(
            conn,
            where_sql="WHERE br.user_id = %s",
            params=(user["id"],),
            order_sql="ORDER BY br.usage_date DESC, br.start_time DESC, br.id DESC",
        )
    return {"requests": records}


@router.post("/requests/{booking_id}/cancel")
def cancel_my_request(request: Request, booking_id: int):
    user = check_login(request)
    with get_connection() as conn:
        ensure_active_user(conn, user["id"])
        row = conn.execute(
            "SELECT id, user_id, status FROM booking_requests WHERE id = %s FOR UPDATE",
            (booking_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到此借用申請")
        if row["user_id"] != user["id"]:
            raise HTTPException(status_code=403, detail="只能取消自己的借用申請")
        if row["status"] != "pending":
            raise HTTPException(status_code=400, detail="只有待審核的申請可以自行取消，已核准請洽管理員")

        conn.execute(
            "UPDATE booking_requests SET status = 'cancelled' WHERE id = %s",
            (booking_id,),
        )
    return {"message": "已取消借用申請"}


# ----------------------------------------------------------
# 3. 管理員審核、領用、歸還與紀錄（限 admin）
# ----------------------------------------------------------

@router.get("/admin/requests")
def admin_list_requests(
    request: Request,
    status: str | None = Query(None),
    space_id: int | None = Query(None),
):
    admin = check_role(request, "admin")
    conditions = []
    params: list = []
    if status:
        conditions.append("br.status = %s")
        params.append(status)
    if space_id is not None:
        conditions.append("br.space_id = %s")
        params.append(space_id)

    where_sql = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    order_sql = (
        "ORDER BY CASE WHEN br.status = 'pending' THEN 0 ELSE 1 END, "
        "br.created_at ASC, br.id ASC"
    )

    with get_connection() as conn:
        ensure_active_user(conn, admin["id"])
        records = fetch_bookings_with_items(conn, where_sql=where_sql, params=tuple(params), order_sql=order_sql)

        # 為 pending 案件附帶即時衝突預覽（僅供顯示提示，核准時仍會交易鎖定重算）
        for rec in records:
            rec["space_conflicts"] = []
            rec["item_shortages"] = []
            if rec["status"] != "pending":
                continue

            u_date = parse_date(rec["usage_date"])
            s_time = parse_time(rec["start_time"])
            e_time = parse_time(rec["end_time"])

            if rec["request_type"] == "space_and_items" and rec["space_id"] is not None:
                rec["space_conflicts"] = check_space_conflicts(
                    conn, rec["space_id"], u_date, s_time, e_time, exclude_booking_id=rec["id"]
                )

            if rec["items"]:
                item_ids = [it["item_id"] for it in rec["items"]]
                avail_map = get_item_availability(
                    conn, u_date, s_time, e_time, item_ids=item_ids, exclude_booking_id=rec["id"]
                )
                for it in rec["items"]:
                    info = avail_map.get(it["item_id"])
                    if info and info["available_quantity"] < it["requested_qty"]:
                        rec["item_shortages"].append({
                            "item_name": it["item_name"],
                            "requested_qty": it["requested_qty"],
                            "available_quantity": info["available_quantity"],
                        })

    return {"requests": records}


@router.post("/admin/requests/{booking_id}/approve")
def admin_approve_request(
    request: Request,
    booking_id: int,
    review_comment: str = Form(""),
):
    admin = check_role(request, "admin")

    with get_connection() as conn:
        ensure_active_user(conn, admin["id"])

        row = conn.execute(
            "SELECT * FROM booking_requests WHERE id = %s FOR UPDATE",
            (booking_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到此借用申請")
        if row["status"] != "pending":
            raise HTTPException(status_code=400, detail="只有待審核的申請可以核准")

        # 依固定順序鎖定教室與物品列，防止併發超借與死鎖
        if row["request_type"] == "space_and_items" and row["space_id"] is not None:
            conn.execute("SELECT id FROM spaces WHERE id = %s FOR UPDATE", (row["space_id"],)).fetchone()
            if not is_space_active(conn, row["space_id"]):
                raise HTTPException(status_code=409, detail="該教室已被停用，無法核准借用")
            conflicts = check_space_conflicts(
                conn, row["space_id"], row["usage_date"], row["start_time"], row["end_time"],
                exclude_booking_id=booking_id,
            )
            if conflicts:
                first = conflicts[0]
                raise HTTPException(
                    status_code=409,
                    detail=f"教室時段衝突：與 {first['start_time']}–{first['end_time']} {first['title']} 重疊",
                )

        req_items = conn.execute(
            """
            SELECT bri.item_id, bri.requested_qty, bi.name
            FROM booking_request_items bri
            JOIN booking_items bi ON bi.id = bri.item_id
            WHERE bri.booking_id = %s
            ORDER BY bri.item_id ASC
            """,
            (booking_id,),
        ).fetchall()

        if req_items:
            item_ids = [r["item_id"] for r in req_items]
            conn.execute(
                "SELECT id FROM booking_items WHERE id = ANY(%s) ORDER BY id ASC FOR UPDATE",
                (item_ids,),
            ).fetchall()

            avail_map = get_item_availability(
                conn, row["usage_date"], row["start_time"], row["end_time"],
                item_ids=item_ids, exclude_booking_id=booking_id,
            )
            shortages = []
            for r in req_items:
                avail = avail_map.get(r["item_id"], {}).get("available_quantity", 0)
                if avail < r["requested_qty"]:
                    shortages.append(f"{r['name']}（需要 {r['requested_qty']}，剩餘 {avail}）")
            if shortages:
                raise HTTPException(
                    status_code=409,
                    detail="同時段物品庫存不足，無法核准：" + "、".join(shortages),
                )

        conn.execute(
            """
            UPDATE booking_requests
            SET status = 'approved',
                review_comment = %s,
                reviewed_by = %s,
                reviewed_at = LOCALTIMESTAMP(0)
            WHERE id = %s
            """,
            (review_comment.strip(), admin["id"], booking_id),
        )

        # 查詢是否還有其他衝突的待審核案件，提醒管理員處理
        conflicting_pending = []
        if row["request_type"] == "space_and_items" and row["space_id"] is not None:
            pending_rows = conn.execute(
                """
                SELECT br.id, u.name AS applicant_name
                FROM booking_requests br
                JOIN users u ON u.id = br.user_id
                WHERE br.id <> %s
                  AND br.space_id = %s
                  AND br.usage_date = %s
                  AND br.status = 'pending'
                  AND br.start_time < %s
                  AND %s < br.end_time
                ORDER BY br.created_at ASC
                """,
                (booking_id, row["space_id"], row["usage_date"], row["end_time"], row["start_time"]),
            ).fetchall()
            conflicting_pending = pending_rows

    return {
        "message": "已核准借用申請",
        "conflicting_pending": conflicting_pending,
    }


@router.post("/admin/requests/{booking_id}/reject")
def admin_reject_request(
    request: Request,
    booking_id: int,
    review_comment: str = Form(""),
):
    admin = check_role(request, "admin")
    with get_connection() as conn:
        ensure_active_user(conn, admin["id"])
        row = conn.execute(
            "SELECT status FROM booking_requests WHERE id = %s FOR UPDATE",
            (booking_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到此借用申請")
        if row["status"] != "pending":
            raise HTTPException(status_code=400, detail="只有待審核的申請可以退件")

        conn.execute(
            """
            UPDATE booking_requests
            SET status = 'rejected',
                review_comment = %s,
                reviewed_by = %s,
                reviewed_at = LOCALTIMESTAMP(0)
            WHERE id = %s
            """,
            (review_comment.strip(), admin["id"], booking_id),
        )
    return {"message": "已退件"}


@router.post("/admin/requests/{booking_id}/cancel")
def admin_cancel_request(
    request: Request,
    booking_id: int,
    review_comment: str = Form(""),
):
    admin = check_role(request, "admin")
    with get_connection() as conn:
        ensure_active_user(conn, admin["id"])
        row = conn.execute(
            "SELECT status FROM booking_requests WHERE id = %s FOR UPDATE",
            (booking_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到此借用申請")
        if row["status"] != "approved":
            raise HTTPException(status_code=400, detail="管理員只能取消已核准尚未領用的借用")

        conn.execute(
            """
            UPDATE booking_requests
            SET status = 'cancelled',
                review_comment = CASE WHEN %s <> '' THEN %s ELSE review_comment END,
                reviewed_by = %s,
                reviewed_at = LOCALTIMESTAMP(0)
            WHERE id = %s
            """,
            (review_comment.strip(), review_comment.strip(), admin["id"], booking_id),
        )
    return {"message": "已取消該筆核准借用"}


@router.post("/admin/requests/{booking_id}/checkout")
def admin_checkout_request(
    request: Request,
    booking_id: int,
    items_json: str = Form("[]"),
):
    admin = check_role(request, "admin")
    qty_override: dict[int, int] = {}
    if items_json and items_json.strip() not in ("", "[]"):
        try:
            parsed = json.loads(items_json)
            for entry in parsed:
                qty_override[int(entry["item_id"])] = int(entry["qty"])
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as err:
            raise HTTPException(status_code=400, detail="領用物品數量格式錯誤") from err

    with get_connection() as conn:
        ensure_active_user(conn, admin["id"])
        row = conn.execute(
            "SELECT status FROM booking_requests WHERE id = %s FOR UPDATE",
            (booking_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到此借用申請")
        if row["status"] != "approved":
            raise HTTPException(status_code=400, detail="只有已核准的申請可以登記領用")

        req_items = conn.execute(
            "SELECT id, item_id, requested_qty FROM booking_request_items WHERE booking_id = %s",
            (booking_id,),
        ).fetchall()
        for ri in req_items:
            actual_qty = qty_override.get(ri["item_id"], ri["requested_qty"])
            if actual_qty < 0:
                raise HTTPException(status_code=400, detail="實際領用數量不可小於 0")
            conn.execute(
                "UPDATE booking_request_items SET actual_checkout_qty = %s WHERE id = %s",
                (actual_qty, ri["id"]),
            )

        conn.execute(
            """
            UPDATE booking_requests
            SET status = 'checked_out',
                checked_out_by = %s,
                checked_out_at = LOCALTIMESTAMP(0)
            WHERE id = %s
            """,
            (admin["id"], booking_id),
        )
    return {"message": "已登記領用借出"}


@router.post("/admin/requests/{booking_id}/return")
def admin_return_request(
    request: Request,
    booking_id: int,
    items_json: str = Form("[]"),
    has_issue: str = Form("false"),
    issue_note: str = Form(""),
):
    admin = check_role(request, "admin")
    qty_override: dict[int, int] = {}
    if items_json and items_json.strip() not in ("", "[]"):
        try:
            parsed = json.loads(items_json)
            for entry in parsed:
                qty_override[int(entry["item_id"])] = int(entry["qty"])
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as err:
            raise HTTPException(status_code=400, detail="歸還物品數量格式錯誤") from err

    issue_flag = has_issue.strip().lower() in ("true", "1", "yes", "on")

    with get_connection() as conn:
        ensure_active_user(conn, admin["id"])
        row = conn.execute(
            "SELECT status FROM booking_requests WHERE id = %s FOR UPDATE",
            (booking_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="找不到此借用申請")
        if row["status"] != "checked_out":
            raise HTTPException(status_code=400, detail="只有已借出的申請可以登記歸還")

        req_items = conn.execute(
            "SELECT id, item_id, requested_qty, actual_checkout_qty FROM booking_request_items WHERE booking_id = %s",
            (booking_id,),
        ).fetchall()
        for ri in req_items:
            checkout_qty = ri["actual_checkout_qty"] if ri["actual_checkout_qty"] is not None else ri["requested_qty"]
            return_qty = qty_override.get(ri["item_id"], checkout_qty)
            if return_qty < 0:
                raise HTTPException(status_code=400, detail="實際歸還數量不可小於 0")
            if return_qty != checkout_qty:
                issue_flag = True
            conn.execute(
                "UPDATE booking_request_items SET actual_return_qty = %s WHERE id = %s",
                (return_qty, ri["id"]),
            )

        conn.execute(
            """
            UPDATE booking_requests
            SET status = 'returned',
                returned_by = %s,
                returned_at = LOCALTIMESTAMP(0),
                has_issue = %s,
                issue_note = %s
            WHERE id = %s
            """,
            (admin["id"], issue_flag, issue_note.strip(), booking_id),
        )
    return {"message": "已確認歸還" + ("（已標記異常）" if issue_flag else "")}


# ----------------------------------------------------------
# 4. 管理員物品庫存管理（限 admin）
# ----------------------------------------------------------

@router.get("/admin/items")
def admin_list_items(request: Request):
    admin = check_role(request, "admin")
    with get_connection() as conn:
        ensure_active_user(conn, admin["id"])
        rows = conn.execute(
            """
            SELECT bi.*, s.code AS space_code, s.name AS space_name
            FROM booking_items bi
            LEFT JOIN spaces s ON s.id = bi.space_id
            ORDER BY bi.item_type DESC, bi.id ASC
            """
        ).fetchall()
    return {"items": rows}


@router.post("/admin/items")
def admin_create_item(
    request: Request,
    name: str = Form(...),
    item_type: str = Form("equipment"),
    space_id: int | None = Form(None),
    total_quantity: int = Form(...),
):
    admin = check_role(request, "admin")
    clean_name = name.strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="物品名稱不可為空")
    if item_type not in ("key", "equipment"):
        raise HTTPException(status_code=400, detail="物品類型必須為 key 或 equipment")
    if total_quantity < 0:
        raise HTTPException(status_code=400, detail="總量不可小於 0")
    if item_type == "equipment":
        space_id = None

    with get_connection() as conn:
        ensure_active_user(conn, admin["id"])
        if space_id is not None:
            sp = conn.execute("SELECT id FROM spaces WHERE id = %s", (space_id,)).fetchone()
            if not sp:
                raise HTTPException(status_code=404, detail="關聯教室不存在")

        dup = conn.execute("SELECT id FROM booking_items WHERE name = %s", (clean_name,)).fetchone()
        if dup:
            raise HTTPException(status_code=409, detail="此物品名稱已存在")

        row = conn.execute(
            """
            INSERT INTO booking_items (name, item_type, space_id, total_quantity)
            VALUES (%s, %s, %s, %s)
            RETURNING id
            """,
            (clean_name, item_type, space_id, total_quantity),
        ).fetchone()
    return {"message": "已新增物品", "id": row["id"]}


@router.post("/admin/items/{item_id}/update")
def admin_update_item(
    request: Request,
    item_id: int,
    name: str = Form(...),
    item_type: str = Form("equipment"),
    space_id: int | None = Form(None),
    total_quantity: int = Form(...),
    is_active: str = Form("true"),
):
    admin = check_role(request, "admin")
    clean_name = name.strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="物品名稱不可為空")
    if item_type not in ("key", "equipment"):
        raise HTTPException(status_code=400, detail="物品類型必須為 key 或 equipment")
    if total_quantity < 0:
        raise HTTPException(status_code=400, detail="總量不可小於 0")
    if item_type == "equipment":
        space_id = None
    active_flag = is_active.strip().lower() in ("true", "1", "yes", "on")

    with get_connection() as conn:
        ensure_active_user(conn, admin["id"])
        existing = conn.execute("SELECT id FROM booking_items WHERE id = %s", (item_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="找不到此物品")

        dup = conn.execute(
            "SELECT id FROM booking_items WHERE name = %s AND id <> %s",
            (clean_name, item_id),
        ).fetchone()
        if dup:
            raise HTTPException(status_code=409, detail="已有其他物品使用此名稱")

        conn.execute(
            """
            UPDATE booking_items
            SET name = %s,
                item_type = %s,
                space_id = %s,
                total_quantity = %s,
                is_active = %s
            WHERE id = %s
            """,
            (clean_name, item_type, space_id, total_quantity, active_flag, item_id),
        )
    return {"message": "已更新物品資料"}


@router.post("/admin/items/{item_id}/delete")
def admin_delete_item(request: Request, item_id: int):
    admin = check_role(request, "admin")
    with get_connection() as conn:
        ensure_active_user(conn, admin["id"])
        existing = conn.execute("SELECT id, name FROM booking_items WHERE id = %s FOR UPDATE", (item_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="找不到此物品")

        used = conn.execute(
            "SELECT 1 FROM booking_request_items WHERE item_id = %s LIMIT 1",
            (item_id,),
        ).fetchone()
        if used:
            raise HTTPException(
                status_code=409,
                detail=f"「{existing['name']}」已有歷史借用紀錄，無法直接刪除；請改為取消勾選「啟用」以停用此物品",
            )

        conn.execute("DELETE FROM booking_items WHERE id = %s", (item_id,))
    return {"message": f"已刪除物品「{existing['name']}」"}
