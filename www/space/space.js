/* Space uses the shared navbar, Session and FormData API helpers. */
'use strict';
const $ = (id) => document.getElementById(id);
const endpoint = '/api/space';
const state = {
    user: null, loggedIn: false, admin: false, floors: [], rooms: [], editing: null, selected: null,
    selectedResource: '', viewer: null, previewObserver: null, view: 'list', page: 0,
    map: null, mapRequest: 0, mapPositions: new Map(), floorRequests: new Map(),
    returnPosition: null, regionRequest: null, filterMessage: '', listVersion: 0, detailVersion: 0,
};
const capacityText = (room) => room.capacity == null ? '容量尚未提供' : `${room.capacity} 人`;
function appendRoomActions(actions, room, detail = false) {
    const style = detail ? 'btn' : 'btn btn-secondary btn-small';
    function add(label, module, enabled) {
        if (enabled && state.loggedIn) {
            actions.append(link(detail ? '前往' + label : label, `/${module}/?space_id=${room.id}`, style));
            return;
        }
        if (!detail) return;
        const disabled = el('button', label, style);
        disabled.type = 'button';
        disabled.disabled = true;
        disabled.title = enabled ? '請先登入' : '此空間未開放線上' + label;
        actions.append(disabled);
    }
    add('借用', 'booking', room.can_book);
    if (['teacher', 'admin'].includes(state.user?.role)) add('排課', 'course', room.can_schedule);
}
const roomHash = (room) => room.id == null ? `#directory-${encodeURIComponent(room.code)}` : `#classroom-${room.id}`;
const roomResource = (room) => room.id == null ? `directory/${encodeURIComponent(room.code)}` : `classrooms/${room.id}`;
const roomKey = (room) => room.id == null ? `directory-${room.code}` : `classroom-${room.id}`;
const selectedKey = () => state.selected ? roomKey(state.selected) : '';

function el(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
}
function button(text, action, className = 'btn btn-secondary btn-small') {
    const node = el('button', text, className);
    node.type = 'button';
    node.addEventListener('click', action);
    return node;
}
function link(text, href, className = '') {
    const node = el('a', text, className);
    node.href = href;
    return node;
}
function externalLink(text, href, className = '') {
    const node = link(text, href, className);
    node.target = '_blank';
    node.rel = 'noopener noreferrer';
    return node;
}
function safeResource(value) {
    if (!value || /[\\\x00-\x1f]/.test(value)) return '';
    try {
        const url = new URL(value, location.origin);
        if (url.username || url.password) return '';
        if (url.protocol === 'https:') return url.href;
        if (url.origin === location.origin && url.pathname.startsWith('/space/assets/')) return url.href;
    } catch { /* malformed URL */ }
    return '';
}
function picture(url, alt) {
    const image = el('img');
    image.alt = alt;
    const source = safeResource(url);
    if (!source) return el('div', '尚未提供照片', 'placeholder');
    image.src = source;
    image.loading = 'lazy';
    image.addEventListener('error', () => image.replaceWith(el('div', '圖片載入失敗，請稍後重試', 'placeholder')), { once: true });
    return image;
}
function tags(room) {
    const group = el('div');
    if (room.is_demo) group.append(el('span', '示範資料', 'tag tag-pending'));
    if (!room.is_active) group.append(el('span', '已停用', 'tag tag-rejected'));
    return group;
}
function sourceNote(source, demo) {
    const note = el('p', `${demo ? '示範素材 · ' : ''}來源：`, 'source-note');
    const url = /^https:\/\/\S+$/.test(source || '') && safeResource(source);
    note.append(url ? externalLink('開啟官方來源', url) : (source || '尚未提供，待管理員查證'));
    return note;
}
function selectOptions(select, rows, emptyLabel) {
    const previous = select.value;
    select.replaceChildren();
    if (emptyLabel !== undefined) select.append(new Option(emptyLabel, ''));
    for (const row of rows) select.append(new Option(row.name, row.id));
    if ([...select.options].some((option) => option.value === previous)) select.value = previous;
}
function syncFloorControls() {
    const id = $('map-floor').value;
    for (const tab of $('floor-tabs').querySelectorAll('.floor-tab')) {
        const active = tab.dataset.floorId === id;
        tab.classList.toggle('active', active);
        tab.setAttribute('aria-pressed', String(active));
    }
}
async function loadFloors() {
    state.floors = (await api(`${endpoint}/floors`)).data;
    selectOptions($('map-floor'), state.floors);
    selectOptions($('room-floor'), state.floors, '尚未指定');
    selectOptions($('edit-floor'), state.floors, '新增樓層');
    if (!$('map-floor').value && state.floors.length) $('map-floor').value = state.floors[0].id;
    $('floor-tabs').replaceChildren();
    for (const floor of state.floors) {
        const tab = button(floor.name, async () => {
            await changeBrowseFloor(floor.id);
        }, 'floor-tab');
        tab.dataset.floorId = floor.id;
        tab.setAttribute('aria-pressed', 'false');
        $('floor-tabs').append(tab);
    }
    syncFloorControls();
}

function roomQuery(ignoreFloor = false) {
    const query = new URLSearchParams();
    query.set('include_directory', 'true');
    for (const [key, value] of new FormData($('filters'))) {
        if (value && !(ignoreFloor && key === 'floor_id')) query.set(key, value);
    }
    if (state.admin && $('include-inactive').checked) query.set('active_only', 'false');
    return query;
}
async function requestRooms(ignoreFloor = false) {
    return (await api(`${endpoint}/classrooms?${roomQuery(ignoreFloor)}`)).data;
}
function updateSelectionNotice() {
    const notice = $('selection-notice');
    notice.replaceChildren();
    if (state.filterMessage) {
        notice.classList.remove('hidden');
        notice.append(el('span', state.filterMessage));
        return;
    }
    if (!state.selected || state.rooms.some((room) => roomKey(room) === selectedKey())) {
        notice.classList.add('hidden');
        return;
    }
    notice.classList.remove('hidden');
    notice.append(el('span', `目前篩選條件未包含 ${state.selected.code}，已保留其卡片與詳細資訊。`),
        button('清除篩選並顯示', async () => {
            $('q').value = '';
            $('filter-type').value = '';
            $('min-capacity').value = '';
            $('max-capacity').value = '';
            if (state.admin && !state.selected.is_active) $('include-inactive').checked = true;
            if (state.selected.floor_id) $('map-floor').value = state.selected.floor_id;
            await refreshBrowse();
        }));
}
async function loadRooms() {
    const version = ++state.listVersion;
    $('classroom-list').textContent = '載入空間中…';
    try {
        const rooms = await requestRooms();
        if (version !== state.listVersion) return [];
        state.rooms = rooms;
        state.page = 0;
        renderList();
        updateSelectionNotice();
        return rooms;
    } catch (error) {
        if (version !== state.listVersion) return [];
        state.rooms = [];
        $('result-count').textContent = '';
        $('map-result-count').textContent = '';
        $('classroom-list').replaceChildren(el('p', error.message, 'message message-error'), button('重新載入', refreshBrowse));
        return [];
    }
}
function openLinkFor(room, text = '查看詳細資訊') {
    const anchor = link(text, roomHash(room), 'btn btn-small');
    anchor.addEventListener('click', (event) => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        state.filterMessage = '';
        showDetail(roomResource(room), { updateHash: true, scroll: true });
    });
    return anchor;
}
function visibleRooms() {
    return state.selected && !state.rooms.some((room) => roomKey(room) === selectedKey())
        ? [state.selected, ...state.rooms] : state.rooms;
}
function selectedCard() {
    return $('classroom-list').querySelector('.room-card.selected');
}
function revealSelected({ scroll = false } = {}) {
    const index = visibleRooms().findIndex((room) => roomKey(room) === selectedKey());
    if (index < 0) return;
    state.page = Math.floor(index / 12);
    renderList();
    if (scroll) {
        const card = selectedCard();
        card?.scrollIntoView({ block: 'start' });
        card?.querySelector('a')?.focus({ preventScroll: true });
    }
}
function renderList() {
    const host = $('classroom-list');
    host.replaceChildren();
    $('result-pages').replaceChildren();
    $('result-count').textContent = `共 ${state.rooms.length} 筆`;
    $('map-result-count').textContent = `${state.rooms.length} 個空間`;
    const rooms = visibleRooms();
    if (!rooms.length) {
        host.append(el('p', '沒有符合條件的空間，請調整搜尋條件。', 'placeholder'));
        return;
    }
    const start = state.page * 12;
    for (const room of rooms.slice(start, start + 12)) {
        const card = el('article', undefined, `room-card${roomKey(room) === selectedKey() ? ' selected' : ''}`);
        card.dataset.code = room.code;
        card.append(picture(room.photo_url, `${room.code} ${room.name} 空間照片`));
        const body = el('div', undefined, 'room-body');
        const topRow = el('div', undefined, 'room-card-top');
        topRow.append(el('span', room.code, 'room-code'));
        if (state.admin && room.id != null) {
            topRow.append(button('編輯', () => editRoom(room.id), 'room-edit-btn'));
        }
        body.append(tags(room), topRow, el('h3', room.name),
            el('p', `${room.floor || '樓層待補'} · ${room.space_type || '用途待補'} · ${capacityText(room)}`, 'room-meta'));
        if (room.photo_is_demo) body.append(el('p', '圖片為示範素材，非實景', 'source-note'));
        if (!state.rooms.includes(room)) body.append(el('p', '已選取 · 不在目前篩選結果', 'source-note'));

        const actionsWrap = el('div', undefined, 'room-actions');
        const primaryRow = el('div', undefined, 'room-actions-primary');
        primaryRow.append(openLinkFor(room));
        if (room.floor_id && room.marker_x != null && room.marker_y != null) {
            primaryRow.append(button('平面圖定位', async () => {
                if (await showDetail(roomResource(room), { updateHash: true })) await locateSelectedRoom();
            }));
        }
        actionsWrap.append(primaryRow);

        const secondaryRow = el('div', undefined, 'room-actions-secondary');
        appendRoomActions(secondaryRow, room, false);
        if (secondaryRow.childElementCount > 0) {
            actionsWrap.append(secondaryRow);
        }

        body.append(actionsWrap);
        card.append(body);
        host.append(card);
    }
    const pages = Math.ceil(rooms.length / 12);
    if (pages > 1) {
        const previous = button('上一頁', () => { state.page--; renderList(); $('list-title').scrollIntoView(); });
        const next = button('下一頁', () => { state.page++; renderList(); $('list-title').scrollIntoView(); });
        previous.disabled = state.page === 0;
        next.disabled = state.page + 1 >= pages;
        $('result-pages').append(previous, el('span', `${state.page + 1} / ${pages}`), next);
    }
}

function rememberMap() {
    if (state.view !== 'map') return null;
    const position = state.map?.position();
    if (position) state.mapPositions.set(position.floorId, position);
    return position;
}

function updateMapSelection() {
    state.map?.update(state.selected, new Set(state.rooms.map(roomKey)));
}

async function loadMap({ position, locate } = {}) {
    if (state.view !== 'map') return;
    const version = ++state.mapRequest;
    const id = $('map-floor').value;
    const host = $('floor-map');
    if (!id) {
        host.textContent = '尚未提供樓層。';
        return;
    }

    try {
        if (state.map?.floorId !== id) {
            const saved = state.mapPositions.get(id);
            state.map = null;
            host.textContent = '載入平面圖中…';
            if (!state.floorRequests.has(id)) {
                state.floorRequests.set(id, api(`${endpoint}/floors/${id}`).then(({ data }) => data).catch((error) => {
                    state.floorRequests.delete(id);
                    throw error;
                }));
            }
            state.regionRequest ??= fetch('/space/assets/official-regions.json')
                .then((response) => response.ok ? response.json() : {})
                .catch(() => ({}));
            const [floor, editions] = await Promise.all([state.floorRequests.get(id), state.regionRequest]);
            if (version !== state.mapRequest || state.view !== 'map') return;
            state.map = createFloorMap(host, floor, editions[floor.name], selectFromMap);
            position ??= saved;
        }
        const map = state.map;
        if (!map || !await map.ready || version !== state.mapRequest || state.view !== 'map') return;
        updateMapSelection();
        if (locate) map.locate(locate);
        else if (position) map.restore(position);
    } catch (error) {
        if (version === state.mapRequest) host.replaceChildren(el('p', error.message, 'message message-error'));
    }
}

async function refreshBrowse() {
    syncFloorControls();
    await loadRooms();
    updateMapSelection();
    await loadMap();
}

async function changeBrowseFloor(floorId) {
    rememberMap();
    $('map-floor').value = floorId;
    state.filterMessage = '';
    await refreshBrowse();
}

function updateDetailVisibility() {
    const open = state.view === 'list' && Boolean(state.selectedResource);
    $('detail').classList.toggle('hidden', !open);
    $('view-workspace').classList.toggle('has-detail', open);
}

function setView(mode) {
    if (mode === 'list') rememberMap();
    state.view = mode;
    ++state.mapRequest;
    const map = mode === 'map';
    $('map-view').classList.toggle('hidden', !map);
    $('list-view').classList.toggle('hidden', map);
    $('view-map').classList.toggle('active', map);
    $('view-list').classList.toggle('active', !map);
    $('view-map').setAttribute('aria-pressed', String(map));
    $('view-list').setAttribute('aria-pressed', String(!map));
    updateDetailVisibility();
    if (!map) {
        updateReturnButton();
        requestAnimationFrame(() => state.viewer?.resize());
    }
}

async function openMap({ position, locate } = {}) {
    const previousFloor = $('map-floor').value;
    const floor = position?.floorId ?? locate?.floor_id;
    if (floor != null && String(floor) !== previousFloor) {
        rememberMap();
        $('map-floor').value = floor;
        syncFloorControls();
        await loadRooms();
    }
    setView('map');
    await loadMap({ position: position ?? (!locate ? state.mapPositions.get($('map-floor').value) : null), locate });
    if (state.view === 'map') {
        $('map-title').scrollIntoView({ block: 'start' });
        $('map-title').focus({ preventScroll: true });
    }
}

async function locateSelectedRoom() {
    if (state.selected?.floor_id) await openMap({ locate: state.selected });
}

function updateReturnButton() {
    const host = $('return-map-slot');
    if (!host) return;
    host.replaceChildren();
    const position = state.returnPosition;
    if (position && String(state.selected?.floor_id) === position.floorId) {
        host.append(button('← 返回平面圖', () => openMap({ position }), 'btn btn-secondary btn-small'));
    }
}

function relaxFiltersFor(room) {
    const cleared = [];
    const clear = (id, name) => {
        $(id).value = '';
        cleared.push(name);
    };
    const query = $('q').value.trim().toLowerCase();
    if (query && !room.code.toLowerCase().includes(query.replace(/^管(?=.)/, '')) && !room.name.toLowerCase().includes(query)) {
        clear('q', '搜尋');
    }
    if ($('filter-type').value && $('filter-type').value !== room.space_type) clear('filter-type', '空間類型');
    if ($('min-capacity').value && (room.capacity == null || room.capacity < Number($('min-capacity').value))) {
        clear('min-capacity', '最低容量');
    }
    if ($('max-capacity').value && (room.capacity == null || room.capacity > Number($('max-capacity').value))) {
        clear('max-capacity', '最高容量');
    }
    if (state.admin && !room.is_active && !$('include-inactive').checked) {
        $('include-inactive').checked = true;
        cleared.push('啟用狀態');
    }
    return cleared;
}

async function selectFromMap(marker) {
    state.returnPosition = rememberMap();
    state.filterMessage = '';
    setView('list');
    const room = await showDetail(roomResource(marker), { updateHash: true });
    if (!room || state.view !== 'list') return;
    const cleared = relaxFiltersFor(room);
    if (cleared.length) {
        state.filterMessage = `為顯示 ${room.code}，已調整條件（${cleared.join('、')}）。`;
        await loadRooms();
    }
    if (state.selected === room) {
        revealSelected({ scroll: true });
        updateSelectionNotice();
    }
}

function destroyPanorama() {
    if (state.viewer) {
        state.viewer.destroy();
        state.viewer = null;
    }
}
function panoramaView(host, images) {
    const panoramas = images.filter((image) => image.kind === 'panorama');
    if (!panoramas.length) {
        host.append(el('p', '尚未提供 360° 全景。', 'placeholder'));
        return;
    }
    const field = el('div', undefined, 'form-group');
    const label = el('label', '選擇全景資源');
    label.htmlFor = 'panorama-select';
    const select = el('select');
    select.id = 'panorama-select';
    panoramas.forEach((media, index) => select.append(new Option(`${media.is_demo ? '【示範】' : ''}${media.caption || `全景 ${index + 1}`}`, index)));
    field.append(label, select);
    const attribution = el('div');
    const status = el('p', undefined, 'text-muted');
    status.setAttribute('role', 'status');
    const viewer = el('div', undefined, 'panorama');
    host.append(field, attribution, status, viewer, el('p', '拖曳旋轉；滾輪或 + / − 縮放。', 'text-muted'));
    const start = () => {
        destroyPanorama();
        const media = panoramas[Number(select.value)];
        attribution.replaceChildren(sourceNote(media.source, media.is_demo));
        status.textContent = '載入全景中…';
        const url = safeResource(media.url);
        if (!window.pannellum || !url) {
            status.textContent = '全景播放器或圖片無法載入，請檢查資源。';
            return;
        }
        try {
            state.viewer = pannellum.viewer(viewer, {
                type: 'equirectangular', panorama: url, autoLoad: true,
                title: media.is_demo ? '示範全景 · 非管院實景' : media.caption,
                showZoomCtrl: true, mouseZoom: true, keyboardZoom: true, escapeHTML: true,
                strings: { loadingLabel: '載入全景中…', genericWebGLError: '無法啟用 360° 播放器，請確認瀏覽器支援 WebGL。' },
            });
            state.viewer.on('load', () => { status.textContent = media.is_demo ? '示範全景已載入（非管院實景）' : '全景已載入'; });
            state.viewer.on('error', () => { status.textContent = '全景載入失敗，請檢查圖片格式、路徑或外站 CORS 設定。'; });
        } catch {
            status.textContent = '無法開啟全景播放器，請重新整理或改用支援 WebGL 的瀏覽器。';
        }
    };
    select.addEventListener('change', start);
    start();
}

function detailFact(label, value) {
    const fact = el('div', undefined, 'detail-fact');
    fact.append(el('span', label), el('strong', value));
    return fact;
}
function detailSection(title) {
    const section = el('section', undefined, 'detail-section');
    section.append(el('h3', title));
    return section;
}
function locationPreview(room) {
    const section = detailSection('教室位置');
    const preview = el('div', undefined, 'location-preview');
    const heading = el('div', undefined, 'location-preview-heading');
    heading.append(el('strong', `${room.floor || '樓層尚未提供'} · ${room.code}`));
    const locate = button(`${room.floor || '樓層'} · 在平面圖定位`, locateSelectedRoom, 'btn btn-secondary btn-small');
    locate.disabled = !room.floor_id;
    heading.append(locate);
    preview.append(heading);
    const floor = room.floor_plan;
    const source = safeResource(floor?.plan_url);
    if (!floor || !source || room.marker_x == null || room.marker_y == null) {
        preview.append(el('p', room.floor_id ? '尚未提供精確位置；仍可查看完整樓層圖。' : '尚未指定樓層或平面圖。', 'placeholder'));
        section.append(preview);
        return section;
    }
    const stage = el('div', undefined, 'location-preview-stage');
    const layer = el('div', undefined, 'location-preview-map');
    const image = el('img');
    image.alt = `${room.floor} ${room.code} 附近的官方平面圖局部預覽`;
    const marker = el('span', undefined, 'preview-marker');
    marker.dataset.code = room.code;
    marker.style.left = `${room.marker_x}%`;
    marker.style.top = `${room.marker_y}%`;
    layer.append(image, marker);
    stage.append(layer);
    preview.append(stage, el('p', '橘色圓環為目前空間。', 'source-note location-preview-caption'));
    const position = () => {
        if (!image.naturalWidth || !stage.clientWidth) return;
        const stageWidth = stage.clientWidth;
        const stageHeight = stage.clientHeight;
        const mapWidth = stageWidth * 2.8;
        const mapHeight = mapWidth * image.naturalHeight / image.naturalWidth;
        layer.style.width = `${mapWidth}px`;
        const rawLeft = stageWidth / 2 - Number(room.marker_x) / 100 * mapWidth;
        const rawTop = stageHeight / 2 - Number(room.marker_y) / 100 * mapHeight;
        layer.style.left = `${Math.min(0, Math.max(stageWidth - mapWidth, rawLeft))}px`;
        layer.style.top = `${Math.min(0, Math.max(stageHeight - mapHeight, rawTop))}px`;
    };
    image.addEventListener('load', () => {
        position();
        if (window.ResizeObserver && stage.isConnected) {
            state.previewObserver = new ResizeObserver(position);
            state.previewObserver.observe(stage);
        }
    }, { once: true });
    image.addEventListener('error', () => stage.replaceWith(el('p', '官方平面圖無法載入，請改用完整樓層圖。', 'placeholder')), { once: true });
    image.src = source;
    section.append(preview);
    return section;
}
function closeDetail(updateHash = true) {
    destroyPanorama();
    state.previewObserver?.disconnect();
    ++state.detailVersion;
    state.selected = null;
    state.selectedResource = '';
    state.filterMessage = '';
    $('detail').replaceChildren();
    updateDetailVisibility();
    if (updateHash) history.replaceState(history.state, '', location.pathname + location.search);
    renderList();
    updateSelectionNotice();
    updateMapSelection();
}
function renderDetail(room) {
    const host = $('detail');
    host.replaceChildren();
    const header = el('div', undefined, 'detail-header');
    const heading = el('div');
    heading.append(el('span', room.code, 'room-code'));
    const title = el('h2', room.name);
    title.id = 'detail-title';
    heading.append(title);
    const close = button('×', closeDetail, 'detail-close');
    close.setAttribute('aria-label', '關閉教室詳細資訊');
    const returnSlot = el('div');
    returnSlot.id = 'return-map-slot';
    heading.append(returnSlot);
    if (room.floor_id) {
        heading.append(button(`${room.floor} · 在平面圖定位`, locateSelectedRoom,
            'btn btn-secondary btn-small detail-quick-locate'));
    }
    header.append(heading, close);
    const content = el('div', undefined, 'detail-content');
    content.append(tags(room));
    const facts = el('div', undefined, 'detail-summary');
    facts.append(detailFact('所在樓層', room.floor || '尚未提供'), detailFact('官方用途', room.space_type || '尚未提供'),
        detailFact('容納人數', capacityText(room)), detailFact('空間狀態', room.is_active ? '啟用' : '停用'));
    content.append(facts);
    const availability = el('div', undefined, 'actions');
    for (const [label, enabled] of [['借用', room.can_book], ['排課', room.can_schedule]]) {
        availability.append(el('span', (enabled ? '可線上' : '未開放線上') + label,
            `borrow-status${enabled ? ' available' : ''}`));
    }
    content.append(availability, el('p', room.description || '尚未提供空間說明。', 'preserve-lines'));
    if (room.count) content.append(el('p', `官方以群組說明，共 ${room.count} 間；未自行生成個別研究室。`, 'message message-info'));

    const equipment = detailSection('設備資訊');
    equipment.append(el('p', room.equipment || '設備資訊尚未提供。', 'preserve-lines'));
    content.append(equipment);

    const actions = el('div', undefined, 'actions');
    appendRoomActions(actions, room, true);
    if (state.admin && room.id != null) {
        actions.append(button('編輯教室', () => editRoom(room.id)),
            button(room.is_active ? '停用教室' : '重新啟用', () => changeActive(room)));
        if (!room.is_official) actions.append(button('刪除教室', () => removeRoom(room), 'btn btn-danger btn-small'));
    } else if (state.admin && !room.count) {
        actions.append(button('編輯空間／補登容量', () => {
            newRoom();
            state.editing = room;
            fillForm($('room-form'), room);
            $('room-form-title').textContent = `編輯官方空間 ${room.code}`;
            markerEditor();
            openManagement();
        }));
    }
    content.append(actions, locationPreview(room));

    const photosSection = detailSection('教室照片');
    const photos = el('div', undefined, 'photo-grid');
    for (const media of room.images.filter((image) => image.kind === 'photo')) {
        const figure = el('figure');
        figure.append(picture(media.url, media.caption || room.name), el('figcaption', media.caption), sourceNote(media.source, media.is_demo));
        photos.append(figure);
    }
    if (!photos.childElementCount) photos.append(el('p', '尚未提供照片。', 'placeholder'));
    photosSection.append(photos);
    content.append(photosSection);

    const panorama = detailSection('360° 教室全景');
    panoramaView(panorama, room.images);
    content.append(panorama);

    const sources = detailSection('官方資料來源');
    sources.append(sourceNote(room.source, room.is_demo));
    if (room.supplemental?.length) {
        const refs = el('ul');
        for (const item of room.supplemental) {
            const row = el('li');
            row.append(externalLink(item.title, item.url));
            refs.append(row);
        }
        sources.append(refs);
    }
    content.append(sources);
    host.append(header, content);
    updateReturnButton();
}
async function showDetail(resource, options = {}) {
    const version = ++state.detailVersion;
    const host = $('detail');
    destroyPanorama();
    state.previewObserver?.disconnect();
    if (options.updateHash) $('view-workspace').classList.remove('admin-editing');
    state.selectedResource = resource;
    updateDetailVisibility();
    host.replaceChildren(el('p', '載入空間資訊中…', 'detail-loading'));
    try {
        const room = (await api(`${endpoint}/${resource}`)).data;
        if (version !== state.detailVersion) return;
        state.selected = room;
        const targetFloor = room.floor_id == null ? '' : String(room.floor_id);
        if (targetFloor && targetFloor !== $('map-floor').value && options.syncFloor !== false) {
            rememberMap();
            $('map-floor').value = targetFloor;
            syncFloorControls();
            await loadRooms();
            if (version !== state.detailVersion) return;
        }
        if (options.updateHash && location.hash !== roomHash(room)) history.pushState(null, '', roomHash(room));
        renderDetail(room);
        host.scrollTop = 0;
        revealSelected();
        updateSelectionNotice();
        updateMapSelection();
        if (options.scroll && state.view === 'list' && innerWidth <= 860) {
            host.focus({ preventScroll: true });
        }
        return room;
    } catch (error) {
        if (version === state.detailVersion) {
            host.replaceChildren(el('p', error.message, 'message message-error'), button('關閉', () => closeDetail()));
            showMessage($('message'), error.message);
        }
    }
}
async function handleHash() {
    const classroom = /^#classroom-(\d+)$/.exec(location.hash);
    const directory = /^#directory-(.+)$/.exec(location.hash);
    if (!classroom && !directory) {
        closeDetail(false);
        return;
    }
    state.filterMessage = '';
    setView('list');
    const resource = classroom ? `classrooms/${classroom[1]}` : `directory/${directory[1]}`;
    if (await showDetail(resource)) revealSelected({ scroll: true });
}
function findSearchMatch(rooms, query) {
    const normalized = query.trim().toLocaleLowerCase().replace(/^管/, '');
    return rooms.find((room) => room.code.toLocaleLowerCase() === normalized)
        || rooms.find((room) => room.name.toLocaleLowerCase() === query.trim().toLocaleLowerCase())
        || (rooms.length === 1 ? rooms[0] : null);
}
async function applyFilters(locateSearch = false) {
    state.filterMessage = '';
    let rooms = await loadRooms();
    let version = state.listVersion;
    const query = $('q').value.trim();
    let match = locateSearch && query ? findSearchMatch(rooms, query) : null;
    if (locateSearch && query && !match) {
        try {
            const globalRooms = await requestRooms(true);
            if (version !== state.listVersion) return;
            match = findSearchMatch(globalRooms, query);
            if (match?.floor_id) {
                rememberMap();
                $('map-floor').value = match.floor_id;
                syncFloorControls();
                rooms = await loadRooms();
                version = state.listVersion;
            }
        } catch (error) {
            showMessage($('message'), error.message);
        }
    }
    if (match) {
        const room = await showDetail(roomResource(match), { updateHash: true });
        if (room && state.view === 'map') await loadMap({ locate: room });
    } else {
        revealSelected();
        await loadMap();
    }
}

function fillForm(form, data) {
    form.reset();
    for (const input of form.elements) {
        if (!input.name) continue;
        if (input.type === 'checkbox') input.checked = Boolean(data[input.name]);
        else input.value = data[input.name] ?? '';
    }
}
function formData(form) {
    const data = Object.fromEntries(new FormData(form));
    for (const input of form.querySelectorAll('input[type="checkbox"]')) data[input.name] = input.checked;
    delete data.id;
    return data;
}
function markerEditor() {
    const form = $('room-form');
    const floor = state.floors.find((item) => item.id === Number(form.elements.floor_id.value));
    const x = form.elements.marker_x.value;
    const y = form.elements.marker_y.value;
    const host = $('marker-editor');
    host.replaceChildren();
    const source = safeResource(floor?.plan_url);
    if (!source) {
        host.append(el('p', '尚未指定樓層或平面圖。', 'placeholder'));
        return;
    }
    const frame = el('div', undefined, 'map-frame map-editor');
    const image = el('img');
    image.alt = `${floor.name} 座標編輯圖`;
    frame.append(image);
    const point = el('span', '位置', 'editor-marker');
    if (x !== '' && y !== '') {
        point.style.left = `${x}%`;
        point.style.top = `${y}%`;
        frame.append(point);
    }
    frame.addEventListener('click', (event) => {
        if (!image.naturalWidth) return;
        const rect = image.getBoundingClientRect();
        form.elements.marker_x.value = (100 * (event.clientX - rect.left) / rect.width).toFixed(2);
        form.elements.marker_y.value = (100 * (event.clientY - rect.top) / rect.height).toFixed(2);
        markerEditor();
    });
    image.addEventListener('error', () => frame.replaceWith(el('p', '平面圖無法載入。', 'placeholder')), { once: true });
    image.src = source;
    host.append(frame);
}
function newRoom() {
    state.editing = null;
    $('room-form').reset();
    $('room-form').elements.id.value = '';
    $('room-form-title').textContent = '新增教室';
    $('media-form').classList.add('hidden');
    $('media-list').replaceChildren();
    $('media-room-label').textContent = '先儲存或選擇一間教室進行編輯。';
    markerEditor();
}
function openManagement() {
    $('view-workspace').classList.add('admin-editing');
    $('management').scrollIntoView({ behavior: 'smooth' });
}
async function editRoom(id, scroll = true) {
    try {
        const room = (await api(`${endpoint}/classrooms/${id}`)).data;
        state.editing = room;
        fillForm($('room-form'), { ...room, is_bookable: room.booking_approved });
        $('room-form-title').textContent = `編輯教室 ${room.code}（ID ${room.id}）`;
        $('media-room-label').textContent = `目前管理：${room.code} ${room.name}`;
        $('media-form').classList.remove('hidden');
        $('media-form').reset();
        $('media-form').elements.id.value = '';
        renderMediaList(room);
        markerEditor();
        if (scroll) openManagement();
    } catch (error) {
        showMessage($('message'), error.message);
    }
}
function renderMediaList(room) {
    $('media-list').replaceChildren();
    for (const media of room.images) {
        const row = el('div', undefined, 'media-row');
        row.append(el('strong', `${media.kind === 'panorama' ? '360°' : '照片'} · ${media.caption || '未命名'}`),
            el('p', media.url, 'source-note'), sourceNote(media.source, media.is_demo));
        const actions = el('div', undefined, 'actions');
        actions.append(button('修改', () => fillForm($('media-form'), media)), button('移除', () => mutate(async () => {
            if (!confirm('確定移除此媒體資源？')) return false;
            await api(`${endpoint}/classrooms/${room.id}/images/${media.id}`, { method: 'DELETE' });
            await editRoom(room.id, false);
            await refreshPublic();
        }), 'btn btn-danger btn-small'));
        row.append(actions);
        $('media-list').append(row);
    }
    if (!room.images.length) $('media-list').append(el('p', '尚無媒體資源。', 'text-muted'));
}
async function mutate(action) {
    const controls = [...$('management').querySelectorAll('button'), ...$('detail').querySelectorAll('button')];
    controls.forEach((control) => { control.disabled = true; });
    showMessage($('admin-message'), '');
    showMessage($('message'), '');
    try {
        if (await action() !== false) {
            showMessage($('admin-message'), '儲存成功，資料已更新。', 'success');
            showMessage($('message'), '操作成功，資料已更新。', 'success');
            alert('修改成功！資料已更新。');
        }
    } catch (error) {
        showMessage($('admin-message'), error.message);
        showMessage($('message'), error.message);
    } finally {
        controls.forEach((control) => { control.disabled = false; });
    }
}
async function refreshPublic() {
    rememberMap();
    ++state.mapRequest;
    state.floorRequests.clear();
    state.map = null;
    await loadRooms();
    if (state.selectedResource) await showDetail(state.selectedResource, { syncFloor: false });
    await loadMap();
}
function changeActive(room) {
    mutate(async () => {
        if (!confirm(`確定${room.is_active ? '停用' : '啟用'}教室 ${room.code}？歷史資料會保留。`)) return false;
        await api(`${endpoint}/classrooms/${room.id}/active`, { method: 'PATCH', data: { is_active: !room.is_active } });
        if (state.editing?.id === room.id) await editRoom(room.id, false);
        await refreshPublic();
    });
}
function removeRoom(room) {
    mutate(async () => {
        if (!confirm(`確定永久刪除 ${room.code}？有其他模組引用時將拒絕刪除，請改用停用。`)) return false;
        await api(`${endpoint}/classrooms/${room.id}`, { method: 'DELETE' });
        if (state.editing?.id === room.id) newRoom();
        closeDetail();
        await refreshBrowse();
    });
}
function setupAdmin() {
    for (const id of ['manage-link', 'inactive-filter', 'management']) $(id).classList.remove('hidden');
    $('manage-link').addEventListener('click', openManagement);
    $('include-inactive').addEventListener('change', refreshBrowse);
    $('new-room').addEventListener('click', newRoom);
    $('new-media').addEventListener('click', () => { $('media-form').reset(); $('media-form').elements.id.value = ''; });
    $('room-floor').addEventListener('change', () => { $('marker-x').value = ''; $('marker-y').value = ''; markerEditor(); });
    for (const id of ['marker-x', 'marker-y']) $(id).addEventListener('input', markerEditor);
    $('clear-marker').addEventListener('click', () => { $('marker-x').value = ''; $('marker-y').value = ''; markerEditor(); });
    $('edit-floor').addEventListener('change', () => {
        const floor = state.floors.find((item) => item.id === Number($('edit-floor').value));
        fillForm($('floor-form'), floor || { sort_order: 0 });
    });
    $('room-form').addEventListener('submit', (event) => {
        event.preventDefault();
        mutate(async () => {
            const id = $('room-form').elements.id.value;
            const data = formData($('room-form'));
            if (state.editing && state.editing.id == null && !data.capacity) {
                await api(`${endpoint}/directory/${encodeURIComponent(state.editing.code)}`, { method: 'PATCH', data });
                await refreshPublic();
                return;
            }
            const room = (await api(`${endpoint}/classrooms${id ? `/${id}` : ''}`, { method: id ? 'PUT' : 'POST', data })).data;
            await editRoom(room.id, false);
            await refreshPublic();
        });
    });
    $('floor-form').addEventListener('submit', (event) => {
        event.preventDefault();
        mutate(async () => {
            const id = $('floor-form').elements.id.value;
            const floor = (await api(`${endpoint}/floors${id ? `/${id}` : ''}`, { method: id ? 'PUT' : 'POST', data: formData($('floor-form')) })).data;
            await loadFloors();
            $('edit-floor').value = floor.id;
            fillForm($('floor-form'), floor);
            markerEditor();
            await refreshPublic();
        });
    });
    $('media-form').addEventListener('submit', (event) => {
        event.preventDefault();
        mutate(async () => {
            if (!state.editing) throw new Error('請先選擇教室。');
            const id = $('media-form').elements.id.value;
            const spaceId = state.editing.id;
            await api(`${endpoint}/classrooms/${spaceId}/images${id ? `/${id}` : ''}`, { method: id ? 'PUT' : 'POST', data: formData($('media-form')) });
            await editRoom(spaceId, false);
            await refreshPublic();
        });
    });
    markerEditor();
}
async function initialize() {
    const user = await renderNavbar();
    state.user = user;
    state.loggedIn = Boolean(user);
    state.admin = user?.role === 'admin';
    $('view-map').addEventListener('click', () => { if (state.view !== 'map') openMap(); });
    $('view-list').addEventListener('click', () => {
        if (state.view === 'list') return;
        setView('list');
        revealSelected();
    });
    $('filters').addEventListener('submit', (event) => { event.preventDefault(); applyFilters(true); });
    $('reset-filters').addEventListener('click', async () => {
        state.filterMessage = '';
        $('q').value = '';
        $('filter-type').value = '';
        $('min-capacity').value = '';
        $('max-capacity').value = '';
        if (state.selected?.floor_id) $('map-floor').value = state.selected.floor_id;
        else if (state.floors.length) $('map-floor').value = state.floors[0].id;
        await refreshBrowse();
        revealSelected();
    });
    $('map-floor').addEventListener('change', (event) => changeBrowseFloor(event.target.value));
    try {
        await loadFloors();
    } catch (error) {
        showMessage($('message'), error.message);
    }
    if (state.floors.some((floor) => floor.is_demo)) {
        document.querySelectorAll('.demo-control').forEach((node) => node.classList.remove('hidden'));
        document.querySelector('.notice').prepend('測試模式 · ');
    }
    if (state.admin) setupAdmin();
    await refreshBrowse();
    if (location.hash) await handleHash();
    window.addEventListener('hashchange', handleHash);
}
initialize().catch((error) => showMessage($('message'), error.message));
