"""Live browser comparison with the official website and the rollback-only app."""
import json
from pathlib import Path
import re
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[2]
DATA = json.loads((ROOT / 'modules/space/official_catalog.json').read_text(encoding='utf8'))
REGIONS = json.loads((ROOT / 'www/space/assets/official-regions.json').read_text(encoding='utf8'))
LOCAL = 'http://127.0.0.1:8765'

def target(page, code):
    return page.locator(f'#floor-map .map-marker[data-code="{code}"]')


def room_point(page, code, x_fraction=.5, y_fraction=.5):
    return target(page, code).evaluate("""(room, [x, y]) => {
        const box = room.getBBox();
        const point = new DOMPoint(box.x + x * box.width, box.y + y * box.height);
        const p = point.matrixTransform(room.getScreenCTM());
        return {x: p.x, y: p.y, code: document.elementFromPoint(p.x, p.y)?.dataset.code};
    }""", [x_fraction, y_fraction])


def expect_selection(page, code):
    expect(page.locator('#list-view')).to_be_visible()
    expect(page.locator('#detail .room-code').first).to_have_text(code)
    expect(page.locator('.room-card.selected')).to_have_attribute('data-code', code)


def position(page):
    return page.locator('#floor-map .map-viewport').evaluate(
        'viewport => [viewport.scrollLeft, viewport.scrollTop]')


def run():
    output = ROOT / 'docs/space/screenshots/final'
    output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='chrome', headless=True)
        context = browser.new_context(viewport={'width': 1440, 'height': 1080})
        official = context.new_page()
        official.goto(DATA['source'], wait_until='domcontentloaded', timeout=60000)
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        floor_requests = []
        page.on('request', lambda request: floor_requests.append(request.url) if '/api/space/floors/' in request.url else None)
        page.goto(LOCAL + '/space/')
        assert context.request.get(LOCAL + '/__space_test_fixture').json()['schema'].startswith('space_test_')
        expect(page.locator('#list-view')).to_be_visible()
        expect(page.locator('#map-view')).to_be_hidden()
        expect(page.locator('.room-card').first).to_be_visible()
        assert not floor_requests
        page.locator('#view-map').click()
        floors = context.request.get(LOCAL + '/api/space/floors').json()['data']
        assert [f['name'] for f in floors] == [f['name'] for f in DATA['floors']]
        for floor, source in zip(floors, DATA['floors']):
            name = floor['name']
            section = official.locator(f'#floor-{name}')
            image = section.locator('img')
            image.scroll_into_view_if_needed()
            expect(image).to_be_visible()
            official_url = image.evaluate('(img) => img.src')
            assert official_url == source['plan_url'] == floor['plan_url']
            original = section.locator('details > div > div').evaluate_all(
                "(rows) => rows.filter(r => r.children.length === 2 && r.children[1].children.length).map(r => [r.children[0].textContent.trim(), "
                "r.children[1].children[0].textContent.trim(), "
                "r.children[1].lastChild.textContent.trim()])")
            rows = [r for r in DATA['rooms'] if r['floor'] == name]
            assert original == [[r['code'], r['space_type'], r['name']] for r in rows]
            if name == '5F':
                assert re.search(r'75\s*間', section.text_content())
            page.locator('#map-floor').select_option(str(floor['id']))
            mapped = page.locator('#floor-map .map-frame img')
            expect(mapped).to_have_attribute('alt', name + ' 平面圖')
            pins = page.locator('#floor-map .map-marker')
            expect(pins).to_have_count(len(rows), timeout=25000)
            listed_count = len(rows) + (1 if name == '5F' else 0)  # official 75-room group has no guessed pin
            expect(page.locator('#map-result-count')).to_have_text(f'{listed_count} 個空間')
            assert mapped.evaluate('(img) => [img.naturalWidth,img.naturalHeight]') == source['size']
            assert mapped.evaluate('(img) => img.src') == official_url
            expect(page.locator('#floor-map .map-region')).to_have_count(len(REGIONS[name]['regions']))
            page.locator('#floor-map').get_by_role('button', name='＋ 放大', exact=True).click()
            for width in (1440, 390):
                page.set_viewport_size({'width': width, 'height': 900})
                overlay = page.locator('#floor-map .map-overlay')
                assert overlay.evaluate("""overlay => {
                    const a = overlay.getBoundingClientRect();
                    const b = overlay.previousElementSibling.getBoundingClientRect();
                    return ['x', 'y', 'width', 'height'].every(key => Math.abs(a[key] - b[key]) < .1);
                }""")
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.set_viewport_size({'width': 1440, 'height': 1080})
            print(f'PASS {name}: official image, {len(rows)} labels, SVG aligned at desktop and mobile widths')

        floor_2f = next(f for f in floors if f['name'] == '2F')
        page.locator('#map-floor').select_option(str(floor_2f['id']))
        expect(target(page, '241')).to_be_visible()
        page.get_by_role('button', name='恢復比例').click()
        page.locator('#view-list').click()
        for query in ('204', '241', '203'):
            page.locator('#q').fill(query)
            page.locator('#filters button[type=submit]').click()
            expect_selection(page, query)
        expect(page.get_by_role('button', name='← 返回平面圖')).to_have_count(0)
        page.locator('#filter-type').select_option('教學')
        page.locator('#min-capacity').fill('35')
        page.locator('#filters button[type=submit]').click()
        expect(page.locator('#result-count')).to_have_text('共 1 筆')
        page.locator('.room-card.selected').get_by_role('button', name='在平面圖定位').click()
        expect(target(page, '203')).to_have_class(re.compile(r'\bselected\b'))
        expect(page.locator('.map-zoom-label')).to_have_text('150%')

        # A drag beginning and ending inside the 241 zone must not select it.
        target(page, '241').scroll_into_view_if_needed()
        point = room_point(page, '241', .73, .58)
        assert point['code'] == '241', point
        start = position(page)
        page.mouse.move(point['x'], point['y'])
        page.mouse.down()
        page.mouse.move(point['x'] - 55, point['y'] + 32, steps=8)
        page.mouse.up()
        expect(page.locator('#map-view')).to_be_visible()
        before = position(page)
        assert before != start and before[0] > 0 and before[1] > 0, (start, before)

        # Click near an edge of 241, away from its old single point.
        point = room_point(page, '241', .78, .31)
        assert point['code'] == '241', point
        page.mouse.move(point['x'], point['y'])
        expect(page.locator('#floor-map .map-hover-label')).to_contain_text('241')
        page.mouse.click(point['x'], point['y'])
        expect_selection(page, '241')
        expect(page.locator('.room-card.selected')).to_be_in_viewport()
        expect(page.locator('#q')).to_have_value('')
        expect(page.locator('#filter-type')).to_have_value('教學')
        expect(page.locator('#min-capacity')).to_have_value('35')
        expect(page.locator('#selection-notice')).to_contain_text('搜尋')
        preview = page.locator('#detail .location-preview-stage')
        expect(preview).to_be_visible()
        expect(page.locator('#detail .map-viewport')).to_have_count(0)
        page.locator('#detail').screenshot(path=str(output / 'desktop-detail.png'))
        page.screenshot(path=str(output / 'desktop-list.png'))

        request_count = len(floor_requests)
        page.get_by_role('button', name='← 返回平面圖').click()
        expect(target(page, '241')).to_have_class(re.compile(r'\bselected\b'))
        expect(page.locator('.map-zoom-label')).to_have_text('150%')
        assert position(page) == before, (position(page), before)
        assert len(floor_requests) == request_count
        print(f'PASS return to 241: 2F at 150%, scroll {tuple(before)}, reused floor data')
        page.locator('#map-view').screenshot(path=str(output / 'desktop-return-map.png'))

        # A different hover/edge target on the same map must select the correct neighbor.
        target(page, '204').scroll_into_view_if_needed()
        for code, fraction in [('204', .95), ('203', .05)]:
            assert room_point(page, code, fraction, .45)['code'] == code
        gap = target(page, '204').evaluate("""room => {
            const a = room.getBBox(); const b = room.parentElement.querySelector('[data-code="203"]').getBBox();
            const p = new DOMPoint((a.x + a.width + b.x) / 2, a.y + a.height / 2).matrixTransform(room.getScreenCTM());
            return {x: p.x, y: p.y, code: document.elementFromPoint(p.x, p.y)?.dataset.code};
        }""")
        assert gap.get('code') is None
        page.mouse.click(gap['x'], gap['y'])
        expect(page.locator('#map-view')).to_be_visible()
        p204 = room_point(page, '204', .95, .45)
        neighbor_view = position(page)
        page.mouse.click(p204['x'], p204['y'])
        expect_selection(page, '204')
        selected_204_hash = page.evaluate('location.hash')
        page.go_back()
        expect_selection(page, '241')
        page.go_forward()
        expect_selection(page, '204')
        assert page.evaluate('location.hash') == selected_204_hash
        page.get_by_role('button', name='關閉教室詳細資訊').click()
        page.locator('.room-card[data-code="203"]').get_by_role('link', name='查看詳細資訊').click()
        expect_selection(page, '203')
        page.get_by_role('button', name='← 返回平面圖').click()
        expect(target(page, '203')).to_have_class(re.compile(r'\bselected\b'))
        assert position(page) == neighbor_view
        page.locator('#view-list').click()
        page.locator('.location-preview-heading').get_by_role('button', name=re.compile('在平面圖定位')).click()
        expect(target(page, '203')).to_have_class(re.compile(r'\bselected\b'))
        assert position(page) != neighbor_view
        page.locator('#view-list').click()

        # Opening a room on another floor offers active location only.
        page.locator('#filter-type').select_option('')
        page.locator('#min-capacity').fill('')
        page.locator('#q').fill('管441')
        page.locator('#filters button[type=submit]').click()
        expect(page.locator('#detail .room-code').first).to_have_text('441')
        expect(page.locator('#map-floor')).to_have_value(str(floors[4]['id']))
        expect(page.locator('#detail')).to_contain_text('容量尚未提供')
        expect(page.locator('#detail')).to_contain_text('尚未提供 360° 全景')
        expect(page.locator('#detail').get_by_role('link', name='前往借用')).to_have_count(0)
        expect(page.get_by_role('button', name='← 返回平面圖')).to_have_count(0)
        page.locator('#q').fill('B03')
        page.locator('#filters button[type=submit]').click()
        expect(page.locator('#detail-title')).to_contain_text('資安與食安實驗室')
        expect(page.locator('#map-floor')).to_have_value(str(floors[0]['id']))
        print('PASS desktop room edges, drag threshold, filter relaxation, exact return, history and cross-floor selection')

        mobile = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True)
        phone = mobile.new_page()
        phone.on('pageerror', lambda error: errors.append(str(error)))
        phone.goto(LOCAL + '/space/' + selected_204_hash)
        expect_selection(phone, '204')
        expect(phone.locator('#detail .location-preview-stage')).to_be_hidden()
        expect(phone.get_by_role('button', name='← 返回平面圖')).to_have_count(0)
        phone.locator('.detail-quick-locate').tap()
        expect(target(phone, '204')).to_have_class(re.compile(r'\bselected\b'))
        phone.get_by_role('button', name='＋ 放大').tap()
        target(phone, '203').scroll_into_view_if_needed()
        before_drag = position(phone)
        mobile_cdp = mobile.new_cdp_session(phone)
        start = room_point(phone, '203', .68, .50)
        mobile_cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': start['x'], 'y': start['y']}]})
        mobile_cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': start['x']-24, 'y': start['y']-18}]})
        mobile_cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
        expect(phone.locator('#map-view')).to_be_visible()
        mobile_before = position(phone)
        assert mobile_before != before_drag
        touch = room_point(phone, '203')
        assert touch['code'] == '203', touch
        phone.touchscreen.tap(touch['x'], touch['y'])
        expect_selection(phone, '203')
        phone.screenshot(path=str(output / 'mobile-list-return.png'))
        phone.get_by_role('button', name='← 返回平面圖').tap()
        expect(target(phone, '203')).to_have_class(re.compile(r'\bselected\b'))
        expect(phone.locator('.map-zoom-label')).to_have_text('200%')
        assert position(phone) == mobile_before
        assert phone.evaluate('document.documentElement.scrollWidth <= innerWidth')
        phone.screenshot(path=str(output / 'mobile-map-restored.png'))
        target(phone, '204').tap()
        expect_selection(phone, '204')
        phone.locator('.detail-quick-locate').tap()
        expect(target(phone, '204')).to_have_class(re.compile(r'\bselected\b'))
        mobile_cdp.send('Emulation.setPageScaleFactor', {'pageScaleFactor': 1.25})
        phone.wait_for_function('visualViewport.scale === 1.25')
        target(phone, '204').tap()
        expect_selection(phone, '204')
        assert not errors, errors
        print('PASS 390px touch drag/tap, 200% return, and 125% browser visual zoom')
        browser.close()


if __name__ == '__main__':
    run()
