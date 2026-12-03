"""Regression checks for the measured hit areas and official image versions."""
from itertools import combinations
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


def read_json(relative_path):
    return json.loads((ROOT / relative_path).read_text(encoding='utf-8'))


class OfficialMapRegionsTests(unittest.TestCase):
    def test_regions_match_catalog_plans_and_do_not_overlap(self):
        catalog = read_json('modules/space/official_catalog.json')
        editions = read_json('www/space/assets/official-regions.json')
        pending = set()
        for floor in catalog['floors']:
            name = floor['name']
            edition = editions[name]
            for field in ('plan_url', 'size', 'sha256'):
                self.assertEqual(edition[field], floor[field])
            rooms = {room['code']: room for room in catalog['rooms'] if room['floor'] == name}
            bounds = {}
            width, height = edition['size']
            for code, region in edition['regions'].items():
                room = rooms.pop(code)
                self.assertEqual(region['anchor'], [room['marker_x'], room['marker_y']])
                if 'rect' in region:
                    left, top, right, bottom = region['rect']
                else:
                    xs, ys = zip(*region['polygon'])
                    left, top, right, bottom = min(xs), min(ys), max(xs), max(ys)
                    self.assertGreaterEqual(len(xs), 3)
                self.assertTrue(0 <= left < right <= width and 0 <= top < bottom <= height, (name, code))
                # Edge labels can place the imported marker outside the conservative inset.
                inset_allowance = 8 * 4
                self.assertTrue(left-inset_allowance < room['marker_x'] * width / 100 < right+inset_allowance, (name, code))
                self.assertTrue(top-inset_allowance < room['marker_y'] * height / 100 < bottom+inset_allowance, (name, code))
                bounds[code] = left, top, right, bottom
            for a, b in combinations(bounds, 2):
                x0, y0, x1, y1 = bounds[a]
                left, top, right, bottom = bounds[b]
                self.assertTrue(x1 <= left or right <= x0 or y1 <= top or bottom <= y0, (name, a, b))
            pending.update(rooms)
        self.assertEqual(pending, {'B08', '303', '309', '313', '316', '351', '406'})
        self.assertNotIn(catalog['group']['code'], editions['5F']['regions'])
