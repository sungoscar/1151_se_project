"""Rollback-only Playwright acceptance test for Space public and admin UI.

uv run --no-project --with playwright python -u tests/space/browser_test.py
"""
import re
import uuid
from playwright.sync_api import sync_playwright, expect

URL = 'http://127.0.0.1:8765'


def run():
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='chrome', headless=True,
                                    args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
        context = browser.new_context(viewport={'width': 1440, 'height': 1000})
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('dialog', lambda dialog: dialog.accept())
        page.goto(URL + '/space/')
        assert context.request.get(URL + '/__space_test_fixture').json()['schema'].startswith('space_test_')

        # One shared floor/filter state drives both default map mode and list mode.
        expect(page.locator('#list-view')).to_be_visible()
        expect(page.locator('#map-view')).to_be_hidden()
        expect(page.locator('#view-list')).to_have_attribute('aria-pressed', 'true')
        expect(page.locator('#floor-tabs .floor-tab')).to_have_count(2)
        page.locator('#view-map').click()
        expect(page.locator('#floor-map .map-point')).to_have_count(2)

        page.locator('#view-list').click()
        expect(page.locator('#list-view')).to_be_visible()
        expect(page.locator('#map-view')).to_be_hidden()
        expect(page.locator('.room-card')).to_have_count(2)

        page.locator('#q').fill('203')
        page.locator('#filters button[type=submit]').click()
        expect(page.locator('.room-card')).to_have_count(1)
        expect(page.locator('#detail')).to_be_visible()
        expect(page.locator('#detail-title')).to_contain_text('203 教室')
        expect(page.locator('#detail .location-preview-stage')).to_be_visible()
        expect(page.locator('#detail .map-viewport')).to_have_count(0)
        expect(page.locator('#detail')).to_contain_text('示範全景已載入', timeout=20000)
        page.wait_for_function('state.viewer && state.viewer.isLoaded()')
        preview = page.locator('#detail .location-preview-stage')
        crop = preview.evaluate("""stage => {
            const layer = stage.querySelector('.location-preview-map');
            const marker = stage.querySelector('.preview-marker');
            const s = stage.getBoundingClientRect(), l = layer.getBoundingClientRect(), m = marker.getBoundingClientRect();
            return {scaled: l.width / s.width, markerX: (m.left + m.width / 2 - s.left) / s.width,
                    markerY: (m.top + m.height / 2 - s.top) / s.height};
        }""")
        assert 2.77 < crop['scaled'] < 2.82
        assert .45 < crop['markerX'] < .55 and .45 < crop['markerY'] < .55

        # Panorama, local preview and locate action all belong to the one detail panel.
        old_yaw = page.evaluate('state.viewer.getYaw()')
        canvas = page.locator('#detail .pnlm-dragfix')
        canvas.scroll_into_view_if_needed()
        box = canvas.bounding_box()
        page.mouse.move(box['x'] + box['width'] * .5, box['y'] + box['height'] * .5)
        page.mouse.down()
        page.mouse.move(box['x'] + box['width'] * .7, box['y'] + box['height'] * .5, steps=12)
        page.mouse.up()
        page.wait_for_function('(before) => Math.abs(state.viewer.getYaw() - before) > 1', arg=old_yaw)
        page.locator('#detail').get_by_role('button', name='示意 2F · 在平面圖定位').click()
        expect(page.locator('#map-view')).to_be_visible()
        expect(page.locator('#list-view')).to_be_hidden()
        expect(page.locator('#floor-map .map-marker.selected')).to_have_count(1)
        expect(page.locator('#floor-map .map-frame')).to_have_attribute('style', 'width: 150%;')
        page.locator('#floor-map .map-point[data-code="204"]').click()
        expect(page.locator('#list-view')).to_be_visible()
        expect(page.locator('#detail-title')).to_contain_text('204 教室')
        expect(page.locator('#q')).to_have_value('')
        expect(page.locator('#selection-notice')).to_contain_text('已調整條件')
        print('PASS shared filters, mode switch, single detail, cropped preview and map localization')

        # A filter may exclude the current selection without silently closing it.
        page.locator('#filter-type').select_option('教學')
        page.locator('#filters button[type=submit]').click()
        expect(page.locator('#selection-notice')).to_be_visible()
        expect(page.locator('#detail-title')).to_contain_text('204 教室')
        page.locator('#selection-notice').get_by_role('button', name='清除篩選並顯示').click()
        expect(page.locator('#selection-notice')).to_be_hidden()

        # Existing classroom deep links still open the same panel and synchronize the floor.
        page.goto(URL + '/space/#classroom-2')
        expect(page.locator('#detail-title')).to_contain_text('204 教室')
        expect(page.locator('#map-floor')).to_have_value('1')
        page.set_viewport_size({'width': 390, 'height': 844})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'mobile overflow'
        expect(page.locator('#detail .location-preview-stage')).to_be_hidden()
        expect(page.locator('#detail').get_by_role('button', name='示意 2F · 在平面圖定位')).to_be_visible()
        print('PASS deep link and mobile locate-first detail flow')

        # Role visibility and unchanged administrator CRUD/media workflows.
        page.set_viewport_size({'width': 1440, 'height': 1000})
        for user in ('student1', 'teacher1'):
            assert context.request.post(URL + '/api/auth/login', form={'username': user, 'password': '1234'}).ok
            page.goto(URL + '/space/')
            expect(page.locator('#management')).to_be_hidden()
        assert context.request.post(URL + '/api/auth/login', form={'username': 'admin', 'password': '1234'}).ok
        page.goto(URL + '/space/')
        expect(page.locator('#management')).to_be_visible()
        suffix = uuid.uuid4().hex[:8]
        floor_name = 'Browser floor ' + suffix
        page.locator('#floor-name').fill(floor_name)
        page.locator('#floor-url').fill('/space/assets/demo-plan.svg')
        page.locator('#floor-form input[name=is_demo]').check()
        page.locator('#floor-form button[type=submit]').click()
        expect(page.locator('#admin-message')).to_contain_text('儲存成功')
        page.locator('#room-floor').select_option(label=floor_name)
        page.locator('#room-code').fill('BROWSER-' + suffix)
        page.locator('#room-name').fill('<img src=x onerror=window.spaceXSS=1>')
        page.locator('#room-capacity').fill('24')
        page.locator('#room-form input[name=is_bookable]').check()
        page.locator('#booking-source').fill('隔離測試管理員核准')
        map_image = page.locator('#marker-editor img')
        expect(map_image).to_be_visible()
        map_image.click(position={'x': 70, 'y': 60})
        assert float(page.locator('#marker-x').input_value()) > 0
        page.locator('#room-form button[type=submit]').click()
        expect(page.locator('#room-form-title')).to_contain_text('編輯教室 BROWSER-')
        space_id = int(page.locator('#room-form input[name=id]').input_value())
        page.goto(URL + f'/space/#classroom-{space_id}')
        expect(page.locator('#detail')).to_contain_text('尚未提供 360° 全景')
        expect(page.locator('#detail')).to_contain_text('尚未提供照片')
        assert page.evaluate('window.spaceXSS') is None
        page.locator('#detail').get_by_role('button', name='編輯教室', exact=True).click()
        expect(page.locator('#view-workspace')).to_have_class(re.compile(r'\badmin-editing\b'))
        expect(page.locator('#room-form-title')).to_contain_text('編輯教室 BROWSER-')
        page.locator('#room-name').fill('瀏覽器測試教室')
        page.locator('#room-capacity').fill('36')
        page.locator('#marker-x').fill('32.50')
        page.locator('#marker-y').fill('71.25')
        page.locator('#room-form button[type=submit]').click()
        expect(page.locator('#detail')).to_contain_text('36 人')
        page.reload()
        expect(page.locator('#detail-title')).to_have_text('瀏覽器測試教室')
        page.locator('#detail').get_by_role('button', name=re.compile('在平面圖定位')).click()
        point = page.locator('#floor-map .map-point.selected')
        expect(point).to_be_visible()
        dimensions = page.locator('#floor-map .map-overlay').get_attribute('viewBox').split()
        expect(point).to_have_attribute('cx', str(float(dimensions[2]) * .325).removesuffix('.0'))
        expect(point).to_have_attribute('cy', str(float(dimensions[3]) * .7125).removesuffix('.0'))
        page.locator('#floor-map').get_by_role('button', name='＋ 放大').click()
        page.locator('#map-floor').select_option(label='示意 2F')
        expect(point).to_have_count(0)
        page.locator('#map-floor').select_option(label=floor_name)
        expect(point).to_have_attribute('cy', str(float(dimensions[3]) * .7125).removesuffix('.0'))
        page.locator('#view-list').click()
        page.locator('#detail').get_by_role('button', name='編輯教室', exact=True).click()
        expect(page.locator('#view-workspace')).to_have_class(re.compile(r'\badmin-editing\b'))
        page.locator('#media-kind').select_option('panorama')
        page.locator('#media-url').fill('/space/assets/demo-panorama.png')
        page.locator('#media-caption').fill('瀏覽器示範全景')
        page.locator('#media-form input[name=is_demo]').check()
        page.locator('#media-form button[type=submit]').click()
        expect(page.locator('#detail')).to_contain_text('示範全景已載入', timeout=20000)
        page.locator('#media-kind').select_option('panorama')
        page.locator('#media-url').fill('/space/assets/demo-panorama.png?variant=two')
        page.locator('#media-caption').fill('第二個示範全景')
        page.locator('#media-form input[name=is_demo]').check()
        page.locator('#media-form button[type=submit]').click()
        expect(page.locator('#panorama-select option')).to_have_count(2)
        page.locator('#media-kind').select_option('photo')
        page.locator('#media-url').fill('/space/assets/does-not-exist.png')
        page.locator('#media-form button[type=submit]').click()
        expect(page.locator('#detail')).to_contain_text('圖片載入失敗')
        page.locator('#detail').get_by_role('button', name='停用教室', exact=True).click()
        expect(page.locator('#detail')).to_contain_text('停用')
        expect(page.locator('#detail').get_by_role('link', name='前往借用')).to_have_count(0)
        page.locator('#detail').get_by_role('button', name='重新啟用', exact=True).click()
        expect(page.locator('#detail').get_by_role('link', name='前往借用')).to_be_visible()
        page.locator('#detail').get_by_role('button', name='刪除教室', exact=True).click()
        expect(page.locator('#detail')).to_be_hidden()
        assert context.request.get(URL + f'/api/space/classrooms/{space_id}').status == 404
        empty = context.request.post(URL + '/api/space/classrooms', form={'code': 'EMPTY-' + suffix, 'name': '無素材教室', 'capacity': 1}).json()['data']
        page.goto(URL + f"/space/#classroom-{empty['id']}")
        expect(page.locator('#detail')).to_contain_text('尚未指定樓層或平面圖')
        expect(page.locator('#detail')).to_contain_text('尚未提供 360° 全景')
        assert context.request.delete(URL + f"/api/space/classrooms/{empty['id']}").ok
        assert not errors, errors
        print('PASS role restrictions and administrator floor/classroom/media/coordinate workflows')
        print('PASS responsive layout, XSS handling and no uncaught JavaScript errors')
        context.close()
        browser.close()


if __name__ == '__main__':
    run()
