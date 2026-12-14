/* An image and its SVG hit regions share the original image coordinate system. */
'use strict';

const svgNamespace = 'http://www.w3.org/2000/svg';
function svgElement(name, attributes = {}) {
    const node = document.createElementNS(svgNamespace, name);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    return node;
}

function bindMapPan(viewport, activate) {
    let drag;
    let suppressClick = false;
    viewport.addEventListener('pointerdown', (event) => {
        if (!event.isPrimary || event.button !== 0) return;
        suppressClick = false;
        drag = {
            id: event.pointerId, x: event.clientX, y: event.clientY,
            left: viewport.scrollLeft, top: viewport.scrollTop, moved: false,
            target: event.target.closest('.map-marker'),
        };
    });
    viewport.addEventListener('pointermove', (event) => {
        if (drag?.id !== event.pointerId) return;
        const dx = event.clientX - drag.x;
        const dy = event.clientY - drag.y;
        if (!drag.moved && Math.hypot(dx, dy) < 7) return;
        if (!drag.moved) {
            drag.moved = true;
            viewport.setPointerCapture(event.pointerId);
            viewport.classList.add('dragging');
        }
        viewport.scrollLeft = drag.left - dx;
        viewport.scrollTop = drag.top - dy;
    });
    const finish = (event) => {
        if (drag?.id !== event.pointerId) return;
        const touch = event.pointerType === 'touch';
        const tappedTarget = touch && event.type === 'pointerup' && !drag.moved
            && Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < 7
            && document.elementFromPoint(event.clientX, event.clientY)?.closest('.map-marker') === drag.target
            ? drag.target : null;
        suppressClick = drag.moved || touch;
        drag = null;
        viewport.classList.remove('dragging');
        if (tappedTarget) activate(tappedTarget);
    };
    for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) {
        viewport.addEventListener(type, finish);
    }
    viewport.addEventListener('pointerleave', (event) => { if (!drag?.moved) finish(event); });
    viewport.addEventListener('click', (event) => {
        if (suppressClick && event.detail > 0) event.stopPropagation();
    }, true);
}

function createFloorMap(host, floor, edition, onSelect) {
    host.replaceChildren();
    const source = safeResource(floor?.plan_url);
    if (!source) {
        host.append(el('p', '此樓層尚未提供平面圖。', 'placeholder'));
        return null;
    }

    const toolbar = el('div', undefined, 'map-toolbar');
    const viewport = el('div', undefined, 'map-viewport interactive-map');
    const frame = el('div', undefined, 'map-frame loading');
    const image = el('img');
    const zoomLabel = el('output', '100%', 'map-zoom-label');
    const zoomSlider = el('input', undefined, 'map-zoom-slider');
    zoomSlider.type = 'range';
    zoomSlider.min = '100';
    zoomSlider.max = '400';
    zoomSlider.step = '10';
    zoomSlider.value = '100';
    zoomSlider.setAttribute('aria-label', '平面圖縮放比例');
    const defaultFeedback = '滑鼠移入或以鍵盤選取空間可查看名稱。';
    const feedback = el('p', defaultFeedback, 'map-hover-label');
    const overlay = svgElement('svg', { class: 'map-overlay', role: 'group', 'aria-label': '樓層空間互動區域' });
    const panHint = el('p', '放大後可拖曳圖面。圓點表示僅有定位點的空間。', 'text-muted map-pan-hint');
    const loading = el('p', '載入平面圖中…', 'text-muted');
    const targets = new Map();
    const roomsByTarget = new WeakMap();
    let width, height;
    let zoom = 1;
    let selectionFeedback = defaultFeedback;
    image.alt = `${floor.name} 平面圖${floor.is_demo ? '（示意，非實際配置）' : ''}`;
    image.draggable = false;
    viewport.tabIndex = 0;
    viewport.setAttribute('aria-label', `${floor.name} 可捲動平面圖`);

    const position = () => {
        if (!viewport.clientWidth || !frame.clientHeight || !width) return null;
        return {
            floorId: String(floor.id), zoom, left: viewport.scrollLeft, top: viewport.scrollTop,
            viewportWidth: viewport.clientWidth, viewportHeight: viewport.clientHeight,
            x: (viewport.scrollLeft + viewport.clientWidth / 2) / frame.clientWidth,
            y: (viewport.scrollTop + viewport.clientHeight / 2) / frame.clientHeight,
        };
    };
    function setZoom(value) {
        zoom = Math.min(4, Math.max(1, value));
        const percent = Math.round(zoom * 100);
        frame.style.width = `${percent}%`;
        zoomLabel.value = `${percent}%`;
        zoomSlider.value = String(percent);
        viewport.classList.toggle('zoomed', zoom > 1);
    }
    function place(x, y) {
        viewport.scrollTo(x * frame.clientWidth - viewport.clientWidth / 2,
            y * frame.clientHeight - viewport.clientHeight / 2);
    }
    function changeZoom(step) {
        const before = position();
        setZoom(zoom + step);
        if (before) place(before.x, before.y);
    }
    zoomSlider.addEventListener('input', () => {
        const before = position();
        setZoom(Number(zoomSlider.value) / 100);
        if (before) place(before.x, before.y);
    });
    toolbar.append(button('＋ 放大', () => changeZoom(.5)), button('－ 縮小', () => changeZoom(-.5)),
        zoomSlider, zoomLabel,
        button('恢復比例', () => { setZoom(1); viewport.scrollTo(0, 0); }),
        externalLink(floor.is_demo ? '開啟示意原圖' : '開啟官方原圖', source, 'btn btn-secondary btn-small'),
        sourceNote(floor.source, floor.is_demo));
    bindMapPan(viewport, (target) => onSelect(roomsByTarget.get(target)));
    host.append(toolbar, panHint, loading, viewport, feedback);
    viewport.append(frame);
    frame.append(image, overlay);

    const ready = new Promise((resolve) => {
        image.addEventListener('load', () => {
            width = image.naturalWidth;
            height = image.naturalHeight;
            overlay.setAttribute('viewBox', `0 0 ${width} ${height}`);
            loading.remove();
            frame.classList.remove('loading');
            const regions = !floor.is_demo && edition?.plan_url === floor.plan_url
                && edition.size[0] === width && edition.size[1] === height ? edition.regions : {};
            const points = [];
            const areas = [];

            for (const room of floor.markers) {
                if (room.marker_x == null || room.marker_y == null) continue;
                const x = width * room.marker_x / 100;
                const y = height * room.marker_y / 100;
                const region = Object.hasOwn(regions, room.code) && regions[room.code];
                // An edited marker or replacement plan requires a fresh boundary review.
                const verified = region && region.anchor[0] === room.marker_x && region.anchor[1] === room.marker_y;
                const entry = { room, x, y, region: verified ? region : null };
                (entry.region ? areas : points).push(entry);
            }

            // The interior of a confirmed room takes precedence over a point-only marker.
            for (const entry of [...points, ...areas]) {
                const { room, x, y, region } = entry;
                let shape;
                if (region?.rect) {
                    const [left, top, right, bottom] = region.rect;
                    shape = svgElement('rect', { x: left, y: top, width: right - left, height: bottom - top });
                } else if (region?.polygon) {
                    shape = svgElement('polygon', { points: region.polygon.map((point) => point.join(',')).join(' ') });
                } else {
                    const nearest = Math.min(...points.filter((other) => other !== entry)
                        .map((other) => Math.hypot(x - other.x, y - other.y)));
                    // Keep fallback zones small and disjoint, including identical points.
                    shape = svgElement('circle', { cx: x, cy: y, r: Math.min(width * .012, nearest * .45) });
                }
                const label = `${room.code} ${room.name}${region ? '' : '（僅定位點）'}`;
                shape.setAttribute('class', `map-marker ${region ? 'map-region' : 'map-point'}`);
                shape.setAttribute('tabindex', '0');
                shape.setAttribute('role', 'button');
                shape.setAttribute('aria-label', label);
                shape.dataset.code = room.code;
                const title = svgElement('title');
                title.textContent = label;
                shape.append(title);
                shape.addEventListener('pointerenter', () => { feedback.textContent = label; });
                shape.addEventListener('focus', () => { feedback.textContent = label; });
                shape.addEventListener('pointerleave', () => { feedback.textContent = selectionFeedback; });
                shape.addEventListener('blur', () => { feedback.textContent = selectionFeedback; });
                shape.addEventListener('click', () => onSelect(room));
                shape.addEventListener('keydown', (event) => {
                    if (event.key === 'Enter' || event.key === ' ') {
                        event.preventDefault();
                        onSelect(room);
                    }
                });
                overlay.append(shape);
                targets.set(roomKey(room), shape);
                roomsByTarget.set(shape, room);
            }
            resolve(true);
        }, { once: true });
        image.addEventListener('error', () => {
            loading.remove();
            viewport.replaceWith(el('p', '平面圖無法載入，請使用原圖或來源連結。', 'placeholder'));
            resolve(false);
        }, { once: true });
        image.src = source;
    });

    return {
        floorId: String(floor.id),
        ready,
        position,
        restore(saved) {
            setZoom(saved.zoom);
            if (saved.viewportWidth === viewport.clientWidth && saved.viewportHeight === viewport.clientHeight) {
                viewport.scrollTo(saved.left, saved.top);
            } else {
                place(saved.x, saved.y);
            }
        },
        locate(room) {
            setZoom(Math.max(zoom, 1.5));
            const target = targets.get(roomKey(room));
            if (target) {
                const bounds = target.getBBox();
                place((bounds.x + bounds.width / 2) / width, (bounds.y + bounds.height / 2) / height);
            }
        },
        update(room, matchedKeys) {
            const key = room ? roomKey(room) : '';
            selectionFeedback = targets.has(key) ? `目前選取 ${room.code} ${room.name}` : defaultFeedback;
            feedback.textContent = selectionFeedback;
            for (const [targetKey, target] of targets) {
                const selected = targetKey === key;
                target.classList.toggle('selected', selected);
                target.classList.toggle('filtered-out', !matchedKeys.has(targetKey));
                target.setAttribute('aria-pressed', String(selected));
            }
        },
    };
}
