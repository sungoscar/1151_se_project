"""Audit room fills in the original college plans (Pillow, NumPy and SciPy).

Run with uv run --no-project --with pillow --with numpy --with scipy python tests/space/measure_regions.py.
Outputs candidate measurements for review. It does not modify the directory or official PNGs.
"""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from urllib.request import urlopen

import numpy as np
from PIL import Image
from scipy import ndimage
from scipy.spatial import ConvexHull

CATALOG = Path(__file__).resolve().parents[2] / 'modules/space/official_catalog.json'
STRIDE = 4


def measure(floor, rooms, raw):
    assert sha256(raw).hexdigest() == floor['sha256'], floor['name']
    image = Image.open(BytesIO(raw)).convert('RGB')
    assert list(image.size) == floor['size']
    rgb = np.asarray(image)[::STRIDE, ::STRIDE].astype(np.uint32)
    pixels = rgb[..., 0] << 16 | rgb[..., 1] << 8 | rgb[..., 2]
    height, width = pixels.shape
    colors, counts = np.unique(pixels, return_counts=True)
    palette = colors[np.argsort(counts)[-20:]]
    components = {}
    for color in palette:
        # White space, dark text, and the orange entrance icons are not room fills.
        channels = [int(color >> shift & 255) for shift in (16, 8, 0)]
        if min(channels) > 245 or min(channels) < 150:
            continue
        labels, _ = ndimage.label(pixels == color)
        sizes = np.bincount(labels.ravel())
        components[color] = (labels, ndimage.find_objects(labels), sizes)
    regions = {}
    for room in rooms:
        x, y = (round(room['marker_x'] * width / 100), round(room['marker_y'] * height / 100))
        matches = []
        for color, (labels, boxes, sizes) in components.items():
            local = Counter(labels[y-4:y+5, x-4:x+5].ravel())
            for label, support in local.items():
                if not label or label > len(boxes):
                    continue
                ys, xs = boxes[label - 1]
                if not (xs.start < x < xs.stop and ys.start < y < ys.stop):
                    continue
                area_ratio = sizes[label] / ((xs.stop - xs.start) * (ys.stop - ys.start))
                if support >= 30 and area_ratio >= .75:
                    matches.append((support, int(color), label))
        if len(matches) != 1:
            continue
        _, color, label = matches[0]
        labels, boxes, _ = components[color]
        ys, xs = boxes[label - 1]
        component = labels[ys, xs] == label
        # Use only inner room bounds and leave a gap at the rounded corners.
        rect = None
        for inset in (4, 6, 8):
            inner = component[inset:-inset, inset:-inset]
            if min(inner.shape) >= 12 and all(edge.mean() > .98 for edge in (inner[0], inner[-1], inner[:, 0], inner[:, -1])):
                rect = [xs.start + inset, ys.start + inset, xs.stop - 1 - inset, ys.stop - 1 - inset]
                break
        if rect:
            shape = {'rect': [v * STRIDE for v in rect]}
        elif room['code'] in {'268', '371'}:
            # The two explicitly reviewed D-shaped halls have convex outlines.
            filled = ndimage.binary_fill_holes(component)
            points = np.argwhere(filled)[:, ::-1]
            vertices = points[ConvexHull(points).vertices]
            polygon = [tuple(point) for point in vertices]
            while len(polygon) > 3:
                for i, point in enumerate(polygon):
                    before, after = polygon[i-1], polygon[(i+1) % len(polygon)]
                    dx, dy = after[0]-before[0], after[1]-before[1]
                    distance = abs(dx*(before[1]-point[1])-dy*(before[0]-point[0])) / (dx*dx+dy*dy)**.5
                    if distance < 2:
                        del polygon[i]
                        break
                else:
                    break
            shape = {'polygon': [[int(px + xs.start) * STRIDE, int(py + ys.start) * STRIDE] for px, py in polygon]}
        else:
            continue
        regions[room['code']] = {**shape, 'anchor': [room['marker_x'], room['marker_y']]}
    return regions


if __name__ == '__main__':
    catalog = json.loads(CATALOG.read_text(encoding='utf-8'))
    for floor in catalog['floors']:
        with urlopen(floor['plan_url'], timeout=25) as response:
            rooms = [room for room in catalog['rooms'] if room['floor'] == floor['name']]
            print(json.dumps({
                'plan_url': floor['plan_url'], 'sha256': floor['sha256'], 'size': floor['size'],
                'regions': measure(floor, rooms, response.read())
            }, ensure_ascii=True))
