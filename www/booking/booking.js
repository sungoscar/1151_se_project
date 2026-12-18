// ==========================================================
// www/booking/booking.js
// 空間/物品預約借用模組前端邏輯
// ==========================================================

const BOOKING_STATUS_NAMES = {
    pending: "待審核",
    approved: "已核准",
    rejected: "已退件",
    cancelled: "已取消",
    checked_out: "已借出",
    returned: "已歸還",
    course_approved: "正式排課",
};

const PURPOSE_TYPE_NAMES = {
    meeting: "會議 / 討論",
    lecture: "講座 / 活動",
    seminar: "研討會",
    item_only: "僅借用物品/鑰匙",
    other: "其他用途",
};

const WEEKDAY_NAMES = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"];

// 08:00 到 22:00，每 30 分鐘一個刻度
const TIME_SLOTS = [];
for (let h = 8; h <= 22; h++) {
    TIME_SLOTS.push(`${String(h).padStart(2, "0")}:00`);
    if (h < 22) {
        TIME_SLOTS.push(`${String(h).padStart(2, "0")}:30`);
    }
}

let currentUser = null;
let allSpaces = [];
let allItems = [];
let itemAvailabilityMap = {};
let calendarView = "week"; // "week" | "day"
let selectedDate = formatDateIso(new Date());
let currentWeekStart = getMondayIso(new Date());
let miniCalBaseMonth = new Date(new Date().getFullYear(), new Date().getMonth(), 1);
let handoverContext = null;

function getMondayIso(dateObj) {
    const d = new Date(dateObj.getFullYear(), dateObj.getMonth(), dateObj.getDate());
    const day = d.getDay();
    const diff = day === 0 ? -6 : 1 - day;
    d.setDate(d.getDate() + diff);
    return formatDateIso(d);
}

function formatDateIso(d) {
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
}

function addDaysIso(iso, days) {
    const [y, m, d] = iso.split("-").map(Number);
    const dt = new Date(y, m - 1, d);
    dt.setDate(dt.getDate() + days);
    return formatDateIso(dt);
}

function timeToMinutes(hhmm) {
    const [h, m] = hhmm.split(":").map(Number);
    return h * 60 + m;
}

// ----------------------------------------------------------
// 初始化
// ----------------------------------------------------------
document.addEventListener("DOMContentLoaded", async () => {
    await renderNavbar();
    currentUser = await requireLogin();

    setupTabs();
    populateTimeSelects();
    await loadBaseData();
    setupFormListeners();
    setupCalendarControls();
    setupModalListeners();

    if (currentUser.role === "admin") {
        document.getElementById("tab-btn-admin").classList.remove("hidden");
        document.getElementById("tab-btn-items").classList.remove("hidden");
        setupAdminListeners();
    }

    await refreshCalendar();
    await refreshFormItemAvailability();
});

function setupTabs() {
    const buttons = document.querySelectorAll("#booking-tabs .tab-btn");
    buttons.forEach((btn) => {
        btn.addEventListener("click", async () => {
            buttons.forEach((b) => b.classList.remove("active"));
            btn.classList.add("active");

            document.querySelectorAll(".tab-panel").forEach((p) => p.classList.add("hidden"));
            const targetId = btn.dataset.tab;
            document.getElementById(targetId).classList.remove("hidden");

            if (targetId === "tab-my") {
                await loadMyRequests();
            } else if (targetId === "tab-admin") {
                await loadAdminRequests();
            } else if (targetId === "tab-items") {
                await loadAdminItems();
            } else if (targetId === "tab-calendar") {
                await refreshCalendar();
            }
        });
    });
}

function populateTimeSelects() {
    const startSel = document.getElementById("form-start-time");
    const endSel = document.getElementById("form-end-time");
    startSel.innerHTML = "";
    endSel.innerHTML = "";

    // 開始時間 08:00 ~ 21:30
    for (let i = 0; i < TIME_SLOTS.length - 1; i++) {
        const opt = document.createElement("option");
        opt.value = TIME_SLOTS[i];
        opt.textContent = TIME_SLOTS[i];
        startSel.appendChild(opt);
    }
    // 結束時間 08:30 ~ 22:00
    for (let i = 1; i < TIME_SLOTS.length; i++) {
        const opt = document.createElement("option");
        opt.value = TIME_SLOTS[i];
        opt.textContent = TIME_SLOTS[i];
        endSel.appendChild(opt);
    }

    const todayIso = formatDateIso(new Date());
    const dateInput = document.getElementById("form-usage-date");
    dateInput.min = todayIso;
    dateInput.value = addDaysIso(todayIso, 1);
    startSel.value = "10:00";
    endSel.value = "12:00";
}

async function loadBaseData() {
    const [spacesRes, itemsRes, teachersRes] = await Promise.all([
        api("/api/booking/spaces"),
        api("/api/booking/items"),
        api("/api/booking/teachers"),
    ]);

    allSpaces = spacesRes.spaces || [];
    allItems = itemsRes.items || [];

    const calSpaceSel = document.getElementById("calendar-space-select");
    const formSpaceSel = document.getElementById("form-space-id");
    const newItemSpaceSel = document.getElementById("new-item-space");

    calSpaceSel.innerHTML = "";
    formSpaceSel.innerHTML = "";
    newItemSpaceSel.innerHTML = `<option value="">無</option>`;

    allSpaces.forEach((sp) => {
        const floorPrefix = sp.floor ? `[${sp.floor}] ` : "";
        const displayName = sp.name && sp.name !== `${sp.code} 教室` ? `${sp.code} ${sp.name}` : `${sp.code} 教室`;
        const viewOnlyTag = sp.is_department_managed ? "" : "（僅供查詢）";
        const label = `${floorPrefix}${displayName}（${sp.capacity}人）${viewOnlyTag}`;
        calSpaceSel.add(new Option(label, sp.id));
        if (sp.is_department_managed) {
            formSpaceSel.add(new Option(`${floorPrefix}${displayName}（${sp.capacity}人）`, sp.id));
            newItemSpaceSel.add(new Option(`${sp.code} 教室`, sp.id));
        }
    });

    // 若從 Space 模組帶入 ?space_id= 參數，自動選取該教室；否則預設選取第一間資管系可借教室（203）
    const urlParams = new URLSearchParams(location.search);
    const paramSpaceId = urlParams.get("space_id");
    if (urlParams.has("space_id")) {
        const target = allSpaces.find((s) => String(s.id) === paramSpaceId);
        if (target) calSpaceSel.value = paramSpaceId;
        if (target?.is_department_managed) {
            formSpaceSel.value = paramSpaceId;
        } else {
            for (const sel of target ? [formSpaceSel] : [calSpaceSel, formSpaceSel]) {
                sel.add(new Option("請重新選擇教室", ""), 0);
                sel.value = "";
            }
            showMessage(document.getElementById("global-message"),
                target ? "此教室僅供查詢，請另選可借用教室。" : "指定教室已停用或不存在，請重新選擇教室。", "error");
        }
    } else {
        const firstDept = allSpaces.find((s) => s.is_department_managed);
        if (firstDept) {
            calSpaceSel.value = String(firstDept.id);
            formSpaceSel.value = String(firstDept.id);
        }
    }
    updateSpaceDetailLink();

    const teacherSel = document.getElementById("form-delegated-teacher");
    teacherSel.innerHTML = `<option value="">無（個人／社團申請）</option>`;
    (teachersRes.teachers || []).forEach((t) => {
        teacherSel.add(new Option(`${t.name}（${t.username}）`, t.id));
    });

    renderFormItemsChecklist();
    autoSelectSpaceKey();
}

function updateSpaceDetailLink() {
    const linkEl = document.getElementById("btn-view-space-detail");
    const spaceId = document.getElementById("calendar-space-select").value;
    if (!linkEl) return;
    if (spaceId) {
        linkEl.href = `/space/#classroom-${encodeURIComponent(spaceId)}`;
        const sp = allSpaces.find((s) => String(s.id) === String(spaceId));
        linkEl.title = sp && sp.equipment ? `設備：${sp.equipment}` : "前往空間查詢檢視平面圖與 360° 全景";
    } else {
        linkEl.href = "/space/";
    }
}

// ----------------------------------------------------------
// 日 / 週雙視圖與左側迷你月曆（08:00–22:00 半小時制）
// ----------------------------------------------------------
function setupCalendarControls() {
    document.getElementById("calendar-space-select").addEventListener("change", () => {
        const selectedId = document.getElementById("calendar-space-select").value;
        const sp = allSpaces.find((s) => String(s.id) === String(selectedId));
        if (sp && sp.is_department_managed) {
            document.getElementById("form-space-id").value = selectedId;
            autoSelectSpaceKey();
        }
        updateSpaceDetailLink();
        refreshCalendar();
    });

    document.getElementById("btn-view-day").addEventListener("click", () => switchCalendarView("day"));
    document.getElementById("btn-view-week").addEventListener("click", () => switchCalendarView("week"));

    document.getElementById("btn-prev-period").addEventListener("click", () => {
        if (calendarView === "day") {
            selectedDate = addDaysIso(selectedDate, -1);
            currentWeekStart = getMondayIso(new Date(selectedDate + "T00:00:00"));
        } else {
            currentWeekStart = addDaysIso(currentWeekStart, -7);
            selectedDate = currentWeekStart;
        }
        refreshCalendar();
    });

    document.getElementById("btn-next-period").addEventListener("click", () => {
        if (calendarView === "day") {
            selectedDate = addDaysIso(selectedDate, 1);
            currentWeekStart = getMondayIso(new Date(selectedDate + "T00:00:00"));
        } else {
            currentWeekStart = addDaysIso(currentWeekStart, 7);
            selectedDate = currentWeekStart;
        }
        refreshCalendar();
    });

    document.getElementById("btn-today-period").addEventListener("click", () => {
        const today = new Date();
        selectedDate = formatDateIso(today);
        currentWeekStart = getMondayIso(today);
        miniCalBaseMonth = new Date(today.getFullYear(), today.getMonth(), 1);
        refreshCalendar();
    });
}

function switchCalendarView(view) {
    calendarView = view;
    document.getElementById("btn-view-day").classList.toggle("active", view === "day");
    document.getElementById("btn-view-week").classList.toggle("active", view === "week");
    document.getElementById("calendar-space-group").classList.toggle("hidden", view === "day");
    refreshCalendar();
}

async function refreshCalendar() {
    renderMiniCalendars();
    if (calendarView === "day") {
        await refreshDailyCalendar();
    } else {
        await refreshWeeklyCalendar();
    }
}

function renderMiniCalendars() {
    renderSingleMiniCal("mini-cal-current", miniCalBaseMonth, true);
    const nextMonth = new Date(miniCalBaseMonth.getFullYear(), miniCalBaseMonth.getMonth() + 1, 1);
    renderSingleMiniCal("mini-cal-next", nextMonth, false);
}

function renderSingleMiniCal(containerId, monthDate, showNav) {
    const el = document.getElementById(containerId);
    const year = monthDate.getFullYear();
    const month = monthDate.getMonth();
    const todayIso = formatDateIso(new Date());
    const weekEnd = addDaysIso(currentWeekStart, 6);

    const firstDay = new Date(year, month, 1);
    const startOffset = firstDay.getDay(); // 0=Sun
    const gridStart = new Date(year, month, 1 - startOffset);

    let html = `
        <div class="mini-cal-header">
            ${showNav ? `<button type="button" class="mini-cal-nav" id="mini-cal-prev">‹</button>` : `<span></span>`}
            <span>${year} 年 ${month + 1} 月</span>
            ${showNav ? `<button type="button" class="mini-cal-nav" id="mini-cal-next-btn">›</button>` : `<span></span>`}
        </div>
        <div class="mini-cal-grid">
            <div class="mini-cal-weekday">日</div>
            <div class="mini-cal-weekday">一</div>
            <div class="mini-cal-weekday">二</div>
            <div class="mini-cal-weekday">三</div>
            <div class="mini-cal-weekday">四</div>
            <div class="mini-cal-weekday">五</div>
            <div class="mini-cal-weekday">六</div>
    `;

    for (let i = 0; i < 42; i++) {
        const d = new Date(gridStart.getFullYear(), gridStart.getMonth(), gridStart.getDate() + i);
        const iso = formatDateIso(d);
        const classes = ["mini-cal-day"];
        if (d.getMonth() !== month) classes.push("other-month");
        if (iso === todayIso) classes.push("is-today");
        if (calendarView === "week" && iso >= currentWeekStart && iso <= weekEnd) {
            classes.push("is-in-week");
        }
        if (iso === selectedDate) classes.push("is-selected");
        html += `<button type="button" class="${classes.join(" ")}" data-date="${iso}">${d.getDate()}</button>`;
    }
    html += `</div>`;
    el.innerHTML = html;

    if (showNav) {
        document.getElementById("mini-cal-prev").addEventListener("click", () => {
            miniCalBaseMonth = new Date(year, month - 1, 1);
            renderMiniCalendars();
        });
        document.getElementById("mini-cal-next-btn").addEventListener("click", () => {
            miniCalBaseMonth = new Date(year, month + 1, 1);
            renderMiniCalendars();
        });
    }

    el.querySelectorAll(".mini-cal-day").forEach((btn) => {
        btn.addEventListener("click", () => {
            selectedDate = btn.dataset.date;
            currentWeekStart = getMondayIso(new Date(selectedDate + "T00:00:00"));
            refreshCalendar();
        });
    });
}

async function refreshDailyCalendar() {
    try {
        const data = await api(`/api/booking/daily?usage_date=${encodeURIComponent(selectedDate)}`);
        const dt = new Date(data.usage_date + "T00:00:00");
        const dayNames = ["週日", "週一", "週二", "週三", "週四", "週五", "週六"];
        document.getElementById("period-range-label").textContent = `${data.usage_date}（${dayNames[dt.getDay()]}）全部教室`;

        const columns = (data.spaces || []).map((sp) => ({
            key: String(sp.id),
            label: `${sp.code}（${sp.capacity}人）${sp.is_department_managed ? "" : " 僅查詢"}`,
            dateIso: data.usage_date,
            spaceId: String(sp.id),
            isDepartmentManaged: Boolean(sp.is_department_managed),
        }));

        const bookingsByCol = {};
        columns.forEach((c) => { bookingsByCol[c.key] = []; });
        (data.bookings || []).forEach((b) => {
            const k = String(b.space_id);
            if (bookingsByCol[k]) bookingsByCol[k].push(b);
        });

        renderTimeGrid(columns, bookingsByCol);
    } catch (err) {
        showMessage(document.getElementById("global-message"), err.message, "error");
    }
}

async function refreshWeeklyCalendar() {
    const spaceId = document.getElementById("calendar-space-select").value;
    if (!spaceId) return;

    try {
        const data = await api(`/api/booking/weekly?space_id=${encodeURIComponent(spaceId)}&week_start=${encodeURIComponent(currentWeekStart)}`);
        document.getElementById("period-range-label").textContent = `${data.space.code} 教室｜${data.week_start} ～ ${data.week_end}`;

        const spaceObj = data.space || allSpaces.find((s) => String(s.id) === String(spaceId));
        const isDept = spaceObj ? Boolean(spaceObj.is_department_managed ?? true) : true;
        const columns = data.days.map((dayIso, idx) => ({
            key: dayIso,
            label: `${WEEKDAY_NAMES[idx]} (${dayIso.slice(5)})`,
            dateIso: dayIso,
            spaceId: String(spaceId),
            isDepartmentManaged: isDept,
        }));

        const bookingsByCol = {};
        columns.forEach((c) => { bookingsByCol[c.key] = []; });
        (data.bookings || []).forEach((b) => {
            if (bookingsByCol[b.usage_date]) bookingsByCol[b.usage_date].push(b);
        });

        renderTimeGrid(columns, bookingsByCol);
    } catch (err) {
        showMessage(document.getElementById("global-message"), err.message, "error");
    }
}

function renderTimeGrid(columns, bookingsByCol) {
    const container = document.getElementById("week-calendar");
    container.innerHTML = "";
    container.style.setProperty("--col-count", String(Math.max(1, columns.length)));

    const timeHeader = document.createElement("div");
    timeHeader.className = "cal-header-cell";
    timeHeader.textContent = "時間";
    container.appendChild(timeHeader);

    columns.forEach((colDef) => {
        const hd = document.createElement("div");
        hd.className = "cal-header-cell";
        hd.textContent = colDef.label;
        container.appendChild(hd);
    });

    const timeCol = document.createElement("div");
    for (let i = 0; i < TIME_SLOTS.length - 1; i++) {
        const cell = document.createElement("div");
        cell.className = "cal-time-cell";
        cell.textContent = TIME_SLOTS[i];
        timeCol.appendChild(cell);
    }
    container.appendChild(timeCol);

    const slotHeight = 34;
    const baseMinutes = 8 * 60;
    const dragState = {
        active: false,
        colDef: null,
        colEl: null,
        startIdx: 0,
        currentIdx: 0,
    };

    const clearDragSelection = () => {
        container.querySelectorAll(".cal-slot.is-selecting, .cal-slot.is-selecting-start").forEach((el) => {
            el.classList.remove("is-selecting", "is-selecting-start");
            delete el.dataset.range;
        });
    };

    const updateDragHighlight = () => {
        if (!dragState.colEl) return;
        const minIdx = Math.min(dragState.startIdx, dragState.currentIdx);
        const maxIdx = Math.max(dragState.startIdx, dragState.currentIdx);
        const rangeLabel = `${TIME_SLOTS[minIdx]}–${TIME_SLOTS[maxIdx + 1]}`;
        dragState.colEl.querySelectorAll(".cal-slot").forEach((slotEl, idx) => {
            const inRange = idx >= minIdx && idx <= maxIdx;
            slotEl.classList.toggle("is-selecting", inRange);
            slotEl.classList.toggle("is-selecting-start", idx === minIdx);
            if (idx === minIdx) {
                slotEl.dataset.range = rangeLabel;
            } else {
                delete slotEl.dataset.range;
            }
        });
    };

    const finishDragSelection = () => {
        if (!dragState.active) return;
        const minIdx = Math.min(dragState.startIdx, dragState.currentIdx);
        const maxIdx = Math.max(dragState.startIdx, dragState.currentIdx);
        const startTime = TIME_SLOTS[minIdx];
        const endTime = TIME_SLOTS[maxIdx + 1];
        const targetCol = dragState.colDef;
        dragState.active = false;
        prefillBookingForm(targetCol.dateIso, startTime, endTime, targetCol.spaceId);
    };

    if (window._bookingDragMouseUpHandler) {
        document.removeEventListener("mouseup", window._bookingDragMouseUpHandler);
    }
    window._bookingDragMouseUpHandler = finishDragSelection;
    document.addEventListener("mouseup", finishDragSelection);

    columns.forEach((colDef) => {
        const col = document.createElement("div");
        col.className = "cal-day-column";

        for (let i = 0; i < TIME_SLOTS.length - 1; i++) {
            const slot = document.createElement("div");
            slot.className = "cal-slot";
            const slotTime = TIME_SLOTS[i];
            slot.title = `${colDef.dateIso} ${slotTime}（長按拖移選取時段）`;

            slot.addEventListener("mousedown", (e) => {
                if (e.button !== 0) return;
                e.preventDefault();
                if (colDef.isDepartmentManaged === false) {
                    const sp = allSpaces.find((s) => String(s.id) === String(colDef.spaceId));
                    const code = sp ? sp.code : "此教室";
                    showMessage(
                        document.getElementById("global-message"),
                        `${code} 非資管系管轄教室，僅供查看使用狀況；如需借用請向管院院辦或所屬系辦申請。`,
                        "info"
                    );
                    return;
                }
                if (colDef.dateIso < formatDateIso(new Date())) {
                    clearDragSelection();
                    showMessage(document.getElementById("global-message"), "不可預約過去的日期", "error");
                    showMessage(document.getElementById("form-message"), "不可預約過去的日期", "error");
                    return;
                }
                showMessage(document.getElementById("global-message"), "", "info");
                showMessage(document.getElementById("form-message"), "", "info");
                clearDragSelection();
                dragState.active = true;
                dragState.colDef = colDef;
                dragState.colEl = col;
                dragState.startIdx = i;
                dragState.currentIdx = i;
                updateDragHighlight();
            });

            slot.addEventListener("mouseenter", () => {
                if (!dragState.active || dragState.colEl !== col) return;
                dragState.currentIdx = i;
                updateDragHighlight();
            });

            col.appendChild(slot);
        }

        const colBookings = bookingsByCol[colDef.key] || [];
        colBookings.forEach((b) => {
            const startMin = Math.max(baseMinutes, timeToMinutes(b.start_time));
            const endMin = Math.min(22 * 60, timeToMinutes(b.end_time));
            if (endMin <= startMin) return;

            const topPx = ((startMin - baseMinutes) / 30) * slotHeight;
            const heightPx = Math.max(slotHeight - 2, ((endMin - startMin) / 30) * slotHeight - 2);

            const ev = document.createElement("div");
            ev.className = `cal-event event-${b.status}`;
            ev.style.top = `${topPx}px`;
            ev.style.height = `${heightPx}px`;
            const displayTitle = b.purpose_detail || PURPOSE_TYPE_NAMES[b.purpose_type] || "借用";
            ev.title = `${b.start_time}–${b.end_time}｜${b.applicant_name}：${displayTitle}（${BOOKING_STATUS_NAMES[b.status] || b.status}）`;
            ev.innerHTML = `
                <div class="cal-event-title">${escapeHtml(displayTitle)}</div>
                <div class="cal-event-sub">${escapeHtml(b.applicant_name)}｜${escapeHtml(b.start_time)}–${escapeHtml(b.end_time)}</div>
            `;
            col.appendChild(ev);
        });

        container.appendChild(col);
    });
}

function prefillBookingForm(dayIso, startTime, endTime = null, spaceId = null) {
    const todayIso = formatDateIso(new Date());
    if (dayIso < todayIso) {
        showMessage(document.getElementById("global-message"), "不可預約過去的日期", "error");
        showMessage(document.getElementById("form-message"), "不可預約過去的日期", "error");
        return;
    }

    showMessage(document.getElementById("global-message"), "", "info");
    showMessage(document.getElementById("form-message"), "", "info");

    document.querySelector('input[name="request_type"][value="space_and_items"]').checked = true;
    toggleRequestTypeUI();

    if (spaceId) {
        document.getElementById("form-space-id").value = spaceId;
        autoSelectSpaceKey();
    }

    document.getElementById("form-usage-date").value = dayIso;
    document.getElementById("form-start-time").value = startTime;

    if (endTime) {
        document.getElementById("form-end-time").value = endTime;
    } else {
        const endMinutes = Math.min(22 * 60, timeToMinutes(startTime) + 60);
        const endHh = String(Math.floor(endMinutes / 60)).padStart(2, "0");
        const endMm = String(endMinutes % 60).padStart(2, "0");
        document.getElementById("form-end-time").value = `${endHh}:${endMm}`;
    }

    refreshFormItemAvailability();
    document.getElementById("booking-form-card").scrollIntoView({ behavior: "smooth" });
}

// ----------------------------------------------------------
// 預約表單與物品勾選
// ----------------------------------------------------------
function setupFormListeners() {
    document.querySelectorAll('input[name="request_type"]').forEach((radio) => {
        radio.addEventListener("change", () => {
            toggleRequestTypeUI();
            autoSelectSpaceKey();
        });
    });

    document.getElementById("form-space-id").addEventListener("change", () => {
        autoSelectSpaceKey();
    });

    document.getElementById("form-purpose-type").addEventListener("change", (e) => {
        const isRedirect = e.target.value === "course_redirect";
        document.getElementById("course-redirect-notice").classList.toggle("hidden", !isRedirect);
        document.getElementById("btn-submit-booking").disabled = isRedirect;
    });

    ["form-usage-date", "form-start-time", "form-end-time"].forEach((id) => {
        document.getElementById(id).addEventListener("change", () => {
            const dateVal = document.getElementById("form-usage-date").value;
            if (dateVal && dateVal < formatDateIso(new Date())) {
                showMessage(document.getElementById("form-message"), "不可預約過去的日期", "error");
            } else {
                showMessage(document.getElementById("form-message"), "", "info");
                showMessage(document.getElementById("global-message"), "", "info");
            }
            refreshFormItemAvailability();
        });
    });

    document.getElementById("booking-form").addEventListener("submit", handleBookingSubmit);
}

function toggleRequestTypeUI() {
    const reqType = document.querySelector('input[name="request_type"]:checked').value;
    const spaceGroup = document.getElementById("form-space-group");
    const purposeSel = document.getElementById("form-purpose-type");

    if (reqType === "items_only") {
        spaceGroup.classList.add("hidden");
        if (purposeSel.value !== "item_only" && purposeSel.value !== "course_redirect") {
            purposeSel.value = "item_only";
        }
    } else {
        spaceGroup.classList.remove("hidden");
        if (purposeSel.value === "item_only") {
            purposeSel.value = "meeting";
        }
    }
}

function renderFormItemsChecklist() {
    const container = document.getElementById("form-items-list");
    container.innerHTML = "";

    allItems.forEach((item) => {
        const row = document.createElement("div");
        row.className = "item-check-row";
        row.dataset.itemId = item.id;
        row.dataset.itemType = item.item_type;
        row.dataset.spaceId = item.space_id || "";

        const avail = itemAvailabilityMap[item.id];
        const availText = avail
            ? `剩餘 ${avail.available_quantity} / ${item.total_quantity}`
            : `總計 ${item.total_quantity}`;

        row.innerHTML = `
            <label>
                <input type="checkbox" class="item-checkbox" value="${item.id}">
                <span class="item-info">
                    <span class="item-name" title="${escapeHtml(item.name)}">${escapeHtml(item.name)}</span>
                    <span class="item-avail-hint" id="avail-hint-${item.id}">${availText}</span>
                </span>
            </label>
            <input type="number" class="item-qty-input" id="item-qty-${item.id}" min="1" max="${item.total_quantity}" value="1" disabled>
        `;

        const cb = row.querySelector(".item-checkbox");
        const qtyInput = row.querySelector(".item-qty-input");
        cb.addEventListener("change", () => {
            qtyInput.disabled = !cb.checked;
            row.classList.toggle("is-checked", cb.checked);
        });

        container.appendChild(row);
    });
}

function autoSelectSpaceKey() {
    const reqType = document.querySelector('input[name="request_type"]:checked').value;
    const selectedSpaceId = document.getElementById("form-space-id").value;

    document.querySelectorAll(".item-check-row").forEach((row) => {
        if (row.dataset.itemType !== "key") return;
        const cb = row.querySelector(".item-checkbox");
        const qtyInput = row.querySelector(".item-qty-input");

        if (reqType === "space_and_items" && row.dataset.spaceId === selectedSpaceId) {
            cb.checked = true;
            qtyInput.disabled = false;
            qtyInput.value = "1";
            row.classList.add("is-checked");
        } else {
            cb.checked = false;
            qtyInput.disabled = true;
            row.classList.remove("is-checked");
        }
    });
}

async function refreshFormItemAvailability() {
    const usageDate = document.getElementById("form-usage-date").value;
    const startTime = document.getElementById("form-start-time").value;
    const endTime = document.getElementById("form-end-time").value;
    if (!usageDate || !startTime || !endTime || startTime >= endTime) return;

    try {
        const res = await api(
            `/api/booking/availability/items?usage_date=${encodeURIComponent(usageDate)}&start_time=${encodeURIComponent(startTime)}&end_time=${encodeURIComponent(endTime)}`
        );
        itemAvailabilityMap = {};
        (res.items || []).forEach((it) => {
            itemAvailabilityMap[it.id] = it;
            const hint = document.getElementById(`avail-hint-${it.id}`);
            if (hint) {
                hint.textContent = `剩餘 ${it.available_quantity} / ${it.total_quantity}`;
            }
        });
    } catch {
        // 忽略預覽查詢錯誤
    }
}

async function handleBookingSubmit(e) {
    e.preventDefault();
    const msgEl = document.getElementById("form-message");
    showMessage(msgEl, "", "info");

    const reqType = document.querySelector('input[name="request_type"]:checked').value;
    const purposeType = document.getElementById("form-purpose-type").value;
    if (purposeType === "course_redirect") {
        showMessage(msgEl, "正式授課或補課請至排課模組提交", "error");
        return;
    }

    const items = [];
    document.querySelectorAll(".item-check-row").forEach((row) => {
        const cb = row.querySelector(".item-checkbox");
        const qtyInput = row.querySelector(".item-qty-input");
        if (cb.checked) {
            items.push({ item_id: Number(cb.value), qty: Number(qtyInput.value || 1) });
        }
    });

    const payload = {
        request_type: reqType,
        usage_date: document.getElementById("form-usage-date").value,
        start_time: document.getElementById("form-start-time").value,
        end_time: document.getElementById("form-end-time").value,
        purpose_type: purposeType,
        purpose_detail: document.getElementById("form-purpose-detail").value,
        items_json: JSON.stringify(items),
    };
    if (reqType === "space_and_items") {
        payload.space_id = document.getElementById("form-space-id").value;
        if (!payload.space_id) {
            showMessage(msgEl, "請先選擇可借用教室", "error");
            return;
        }
    }
    const teacherId = document.getElementById("form-delegated-teacher").value;
    if (teacherId) {
        payload.delegated_teacher_id = teacherId;
    }

    try {
        const res = await api("/api/booking/requests", { method: "POST", data: payload });
        showMessage(msgEl, res.message, "success");
        document.getElementById("form-purpose-detail").value = "";
        await refreshCalendar();
        await refreshFormItemAvailability();
    } catch (err) {
        showMessage(msgEl, err.message, "error");
    }
}

// ----------------------------------------------------------
// 我的借用紀錄
// ----------------------------------------------------------
async function loadMyRequests() {
    const tbody = document.querySelector("#my-requests-table tbody");
    tbody.innerHTML = `<tr><td colspan="8" class="text-muted">載入中...</td></tr>`;

    try {
        const res = await api("/api/booking/requests/my");
        const list = res.requests || [];
        if (list.length === 0) {
            tbody.innerHTML = `<tr><td colspan="8" class="text-muted">目前沒有借用紀錄</td></tr>`;
            return;
        }

        tbody.innerHTML = "";
        list.forEach((r) => {
            const tr = document.createElement("tr");
            const spaceLabel = r.request_type === "items_only"
                ? "僅借物品/鑰匙"
                : `${escapeHtml(r.space_code)} 教室`;
            const itemsText = formatItemsSummary(r.items);
            const noteParts = [];
            if (r.review_comment) noteParts.push(`審核：${r.review_comment}`);
            if (r.has_issue) noteParts.push(`歸還異常：${r.issue_note || "數量不符"}`);

            tr.innerHTML = `
                <td>#${r.id}</td>
                <td>${spaceLabel}</td>
                <td>${escapeHtml(r.usage_date)}<br>${escapeHtml(r.start_time)}–${escapeHtml(r.end_time)}</td>
                <td>${escapeHtml(PURPOSE_TYPE_NAMES[r.purpose_type] || r.purpose_type)}${r.purpose_detail ? `<br><span class="text-muted">${escapeHtml(r.purpose_detail)}</span>` : ""}</td>
                <td>${itemsText}</td>
                <td><span class="tag tag-${escapeHtml(r.status)}">${escapeHtml(BOOKING_STATUS_NAMES[r.status] || r.status)}</span></td>
                <td>${escapeHtml(noteParts.join("；") || "—")}</td>
                <td>${r.status === "pending" ? `<button type="button" class="btn btn-danger btn-small btn-cancel-my" data-id="${r.id}">取消</button>` : "—"}</td>
            `;
            tbody.appendChild(tr);
        });

        tbody.querySelectorAll(".btn-cancel-my").forEach((btn) => {
            btn.addEventListener("click", async () => {
                if (!confirm("確定要取消此筆待審核申請嗎？")) return;
                try {
                    await api(`/api/booking/requests/${btn.dataset.id}/cancel`, { method: "POST" });
                    await loadMyRequests();
                    await refreshCalendar();
                } catch (err) {
                    alert(err.message);
                }
            });
        });
    } catch (err) {
        tbody.innerHTML = `<tr><td colspan="8">${escapeHtml(err.message)}</td></tr>`;
    }
}

function formatItemsSummary(items) {
    if (!items || items.length === 0) return "無";
    return items
        .map((it) => `${escapeHtml(it.item_name)} ×${it.requested_qty}`)
        .join("<br>");
}

// ----------------------------------------------------------
// 管理員審核與領用歸還
// ----------------------------------------------------------
function setupAdminListeners() {
    document.getElementById("btn-refresh-my").addEventListener("click", loadMyRequests);
    document.getElementById("btn-refresh-admin").addEventListener("click", loadAdminRequests);
    document.getElementById("admin-filter-status").addEventListener("change", loadAdminRequests);

    document.getElementById("new-item-type").addEventListener("change", (e) => {
        document.getElementById("new-item-space-group").classList.toggle("hidden", e.target.value !== "key");
    });
    document.getElementById("new-item-space-group").classList.add("hidden");

    document.getElementById("create-item-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const msgEl = document.getElementById("item-message");
        const data = {
            name: document.getElementById("new-item-name").value,
            item_type: document.getElementById("new-item-type").value,
            total_quantity: document.getElementById("new-item-qty").value,
        };
        if (data.item_type === "key") {
            const sp = document.getElementById("new-item-space").value;
            if (sp) data.space_id = sp;
        }
        try {
            const res = await api("/api/booking/admin/items", { method: "POST", data });
            showMessage(msgEl, res.message, "success");
            document.getElementById("new-item-name").value = "";
            await loadAdminItems();
            await loadBaseData();
        } catch (err) {
            showMessage(msgEl, err.message, "error");
        }
    });
}

async function loadAdminRequests() {
    const tbody = document.querySelector("#admin-requests-table tbody");
    const statusFilter = document.getElementById("admin-filter-status").value;
    const msgEl = document.getElementById("admin-message");
    tbody.innerHTML = `<tr><td colspan="8" class="text-muted">載入中...</td></tr>`;

    try {
        const qs = statusFilter ? `?status=${encodeURIComponent(statusFilter)}` : "";
        const res = await api(`/api/booking/admin/requests${qs}`);
        const list = res.requests || [];
        if (list.length === 0) {
            tbody.innerHTML = `<tr><td colspan="8" class="text-muted">沒有符合條件的申請</td></tr>`;
            return;
        }

        tbody.innerHTML = "";
        list.forEach((r) => {
            const tr = document.createElement("tr");
            const spaceLabel = r.request_type === "items_only"
                ? "僅借物品/鑰匙"
                : `${escapeHtml(r.space_code)} 教室`;

            let warningsHtml = "";
            if (r.space_conflicts && r.space_conflicts.length > 0) {
                warningsHtml += `<div class="conflict-badge">⚠ 時段衝突（${escapeHtml(r.space_conflicts[0].title)}）</div>`;
            }
            if (r.item_shortages && r.item_shortages.length > 0) {
                const text = r.item_shortages.map((s) => `${s.item_name} 剩 ${s.available_quantity}`).join("、");
                warningsHtml += `<div class="conflict-badge">⚠ 庫存不足（${escapeHtml(text)}）</div>`;
            }
            if (r.has_issue) {
                warningsHtml += `<div class="conflict-badge">⚠ 歸還異常：${escapeHtml(r.issue_note || "數量不符")}</div>`;
            }

            let actionsHtml = "—";
            if (r.status === "pending") {
                actionsHtml = `
                    <div class="action-stack">
                        <input type="text" class="inline-comment" id="comment-${r.id}" placeholder="審核意見（選填）">
                        <div class="toolbar-group">
                            <button type="button" class="btn btn-small btn-approve" data-id="${r.id}">核准</button>
                            <button type="button" class="btn btn-danger btn-small btn-reject" data-id="${r.id}">退件</button>
                        </div>
                    </div>
                `;
            } else if (r.status === "approved") {
                actionsHtml = `
                    <div class="action-stack">
                        <button type="button" class="btn btn-small btn-checkout" data-id="${r.id}">登記領用</button>
                        <button type="button" class="btn btn-danger btn-small btn-admin-cancel" data-id="${r.id}">取消核准</button>
                    </div>
                `;
            } else if (r.status === "checked_out") {
                actionsHtml = `<button type="button" class="btn btn-small btn-return" data-id="${r.id}">確認歸還</button>`;
            }

            const teacherTag = r.delegated_teacher_name ? `<br><span class="text-muted">委託：${escapeHtml(r.delegated_teacher_name)}</span>` : "";

            tr.innerHTML = `
                <td>#${r.id}<br><span class="text-muted">${escapeHtml(r.created_at)}</span></td>
                <td>${escapeHtml(r.applicant_name)}<br><span class="text-muted">${escapeHtml(ROLE_NAMES[r.applicant_role] || r.applicant_role)}</span>${teacherTag}</td>
                <td>${spaceLabel}</td>
                <td>${escapeHtml(r.usage_date)}<br>${escapeHtml(r.start_time)}–${escapeHtml(r.end_time)}</td>
                <td>${escapeHtml(PURPOSE_TYPE_NAMES[r.purpose_type] || r.purpose_type)}${r.purpose_detail ? `<br><span class="text-muted">${escapeHtml(r.purpose_detail)}</span>` : ""}</td>
                <td>${formatItemsSummary(r.items)}</td>
                <td><span class="tag tag-${escapeHtml(r.status)}">${escapeHtml(BOOKING_STATUS_NAMES[r.status] || r.status)}</span>${warningsHtml}</td>
                <td>${actionsHtml}</td>
            `;
            tbody.appendChild(tr);
        });

        const byId = Object.fromEntries(list.map((x) => [String(x.id), x]));

        tbody.querySelectorAll(".btn-approve").forEach((btn) => {
            btn.addEventListener("click", async () => {
                const comment = document.getElementById(`comment-${btn.dataset.id}`).value;
                try {
                    const res = await api(`/api/booking/admin/requests/${btn.dataset.id}/approve`, {
                        method: "POST",
                        data: { review_comment: comment },
                    });
                    let msg = res.message;
                    if (res.conflicting_pending && res.conflicting_pending.length > 0) {
                        const ids = res.conflicting_pending.map((p) => `#${p.id}(${p.applicant_name})`).join("、");
                        msg += `。提醒：同時段尚有待審核申請 ${ids}，請一併退件處理。`;
                    }
                    showMessage(msgEl, msg, "success");
                    await loadAdminRequests();
                    await refreshCalendar();
                } catch (err) {
                    showMessage(msgEl, err.message, "error");
                }
            });
        });

        tbody.querySelectorAll(".btn-reject").forEach((btn) => {
            btn.addEventListener("click", async () => {
                const comment = document.getElementById(`comment-${btn.dataset.id}`).value;
                try {
                    const res = await api(`/api/booking/admin/requests/${btn.dataset.id}/reject`, {
                        method: "POST",
                        data: { review_comment: comment },
                    });
                    showMessage(msgEl, res.message, "success");
                    await loadAdminRequests();
                } catch (err) {
                    showMessage(msgEl, err.message, "error");
                }
            });
        });

        tbody.querySelectorAll(".btn-admin-cancel").forEach((btn) => {
            btn.addEventListener("click", async () => {
                const reason = prompt("請輸入取消原因（選填）：", "");
                if (reason === null) return;
                try {
                    const res = await api(`/api/booking/admin/requests/${btn.dataset.id}/cancel`, {
                        method: "POST",
                        data: { review_comment: reason },
                    });
                    showMessage(msgEl, res.message, "success");
                    await loadAdminRequests();
                    await refreshCalendar();
                } catch (err) {
                    showMessage(msgEl, err.message, "error");
                }
            });
        });

        tbody.querySelectorAll(".btn-checkout").forEach((btn) => {
            btn.addEventListener("click", () => openHandoverModal("checkout", byId[btn.dataset.id]));
        });
        tbody.querySelectorAll(".btn-return").forEach((btn) => {
            btn.addEventListener("click", () => openHandoverModal("return", byId[btn.dataset.id]));
        });
    } catch (err) {
        showMessage(msgEl, err.message, "error");
    }
}

// ----------------------------------------------------------
// 領用 / 歸還彈窗
// ----------------------------------------------------------
function setupModalListeners() {
    document.getElementById("handover-cancel-btn").addEventListener("click", () => {
        document.getElementById("handover-modal").classList.add("hidden");
        handoverContext = null;
    });

    document.getElementById("handover-confirm-btn").addEventListener("click", async () => {
        if (!handoverContext) return;
        const { mode, booking } = handoverContext;

        const itemsPayload = [];
        document.querySelectorAll(".handover-qty-input").forEach((inp) => {
            itemsPayload.push({ item_id: Number(inp.dataset.itemId), qty: Number(inp.value || 0) });
        });

        const data = { items_json: JSON.stringify(itemsPayload) };
        if (mode === "return") {
            data.has_issue = document.getElementById("handover-has-issue").checked ? "true" : "false";
            data.issue_note = document.getElementById("handover-issue-note").value;
        }

        try {
            const url = `/api/booking/admin/requests/${booking.id}/${mode}`;
            const res = await api(url, { method: "POST", data });
            document.getElementById("handover-modal").classList.add("hidden");
            handoverContext = null;
            showMessage(document.getElementById("admin-message"), res.message, "success");
            await loadAdminRequests();
            await refreshCalendar();
        } catch (err) {
            alert(err.message);
        }
    });
}

function openHandoverModal(mode, booking) {
    handoverContext = { mode, booking };
    document.getElementById("handover-modal-title").textContent =
        mode === "checkout" ? `登記領用（#${booking.id}）` : `確認歸還（#${booking.id}）`;
    document.getElementById("handover-modal-info").textContent =
        `${booking.applicant_name}｜${booking.usage_date} ${booking.start_time}–${booking.end_time}`;

    const listEl = document.getElementById("handover-items-list");
    listEl.innerHTML = "";
    if (!booking.items || booking.items.length === 0) {
        listEl.innerHTML = `<div class="text-muted">本筆申請無借用物品</div>`;
    } else {
        booking.items.forEach((it) => {
            const defaultQty = mode === "checkout"
                ? it.requested_qty
                : (it.actual_checkout_qty ?? it.requested_qty);
            const row = document.createElement("div");
            row.className = "handover-row";
            row.innerHTML = `
                <span>${escapeHtml(it.item_name)}（申請 ${it.requested_qty}）</span>
                <input type="number" class="handover-qty-input item-qty-input" data-item-id="${it.item_id}" min="0" value="${defaultQty}">
            `;
            listEl.appendChild(row);
        });
    }

    const extraEl = document.getElementById("handover-return-extra");
    extraEl.classList.toggle("hidden", mode !== "return");
    document.getElementById("handover-has-issue").checked = false;
    document.getElementById("handover-issue-note").value = "";
    document.getElementById("handover-modal").classList.remove("hidden");
}

// ----------------------------------------------------------
// 物品庫存管理
// ----------------------------------------------------------
async function loadAdminItems() {
    const tbody = document.querySelector("#admin-items-table tbody");
    const msgEl = document.getElementById("item-message");
    tbody.innerHTML = `<tr><td colspan="7" class="text-muted">載入中...</td></tr>`;

    try {
        const res = await api("/api/booking/admin/items");
        const items = res.items || [];
        tbody.innerHTML = "";

        items.forEach((it) => {
            const tr = document.createElement("tr");
            const spaceOptions = [`<option value="">無</option>`]
                .concat(allSpaces.map((s) => `<option value="${s.id}" ${it.space_id === s.id ? "selected" : ""}>${escapeHtml(s.code)} 教室</option>`))
                .join("");

            tr.innerHTML = `
                <td>${it.id}</td>
                <td><input type="text" id="edit-name-${it.id}" value="${escapeHtml(it.name)}"></td>
                <td>
                    <select id="edit-type-${it.id}">
                        <option value="equipment" ${it.item_type === "equipment" ? "selected" : ""}>一般物品</option>
                        <option value="key" ${it.item_type === "key" ? "selected" : ""}>教室鑰匙</option>
                    </select>
                </td>
                <td><select id="edit-space-${it.id}">${spaceOptions}</select></td>
                <td><input type="number" id="edit-qty-${it.id}" min="0" value="${it.total_quantity}" style="width:72px"></td>
                <td>
                    <label class="checkbox-inline">
                        <input type="checkbox" id="edit-active-${it.id}" ${it.is_active ? "checked" : ""}> 啟用
                    </label>
                </td>
                <td>
                    <div class="toolbar-group">
                        <button type="button" class="btn btn-small btn-save-item" data-id="${it.id}">儲存</button>
                        <button type="button" class="btn btn-danger btn-small btn-delete-item" data-id="${it.id}" data-name="${escapeHtml(it.name)}">刪除</button>
                    </div>
                </td>
            `;
            tbody.appendChild(tr);
        });

        tbody.querySelectorAll(".btn-save-item").forEach((btn) => {
            btn.addEventListener("click", async () => {
                const id = btn.dataset.id;
                const data = {
                    name: document.getElementById(`edit-name-${id}`).value,
                    item_type: document.getElementById(`edit-type-${id}`).value,
                    total_quantity: document.getElementById(`edit-qty-${id}`).value,
                    is_active: document.getElementById(`edit-active-${id}`).checked ? "true" : "false",
                };
                const sp = document.getElementById(`edit-space-${id}`).value;
                if (data.item_type === "key" && sp) {
                    data.space_id = sp;
                }
                try {
                    const res = await api(`/api/booking/admin/items/${id}/update`, { method: "POST", data });
                    showMessage(msgEl, res.message, "success");
                    alert(res.message || "修改成功！");
                    await loadBaseData();
                } catch (err) {
                    showMessage(msgEl, err.message, "error");
                }
            });
        });

        tbody.querySelectorAll(".btn-delete-item").forEach((btn) => {
            btn.addEventListener("click", async () => {
                const id = btn.dataset.id;
                const name = btn.dataset.name || `#${id}`;
                if (!confirm(`確定要刪除物品「${name}」嗎？`)) return;
                try {
                    const res = await api(`/api/booking/admin/items/${id}/delete`, { method: "POST" });
                    showMessage(msgEl, res.message, "success");
                    await loadAdminItems();
                    await loadBaseData();
                } catch (err) {
                    showMessage(msgEl, err.message, "error");
                }
            });
        });
    } catch (err) {
        showMessage(msgEl, err.message, "error");
    }
}
