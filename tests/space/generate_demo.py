"""Generate an original 2:1 longitude/latitude test grid, not a classroom photo.

No imaging dependencies. PNG is a code-native diagnostic asset, freely reusable.
Run from the repository root: python tests/space/generate_demo.py
"""
from pathlib import Path
import struct
import zlib


def generate():
    width, height = 2048, 1024
    raw = bytearray()
    colors = [(42, 95, 125), (42, 125, 110), (160, 105, 45), (110, 72, 140)]
    for y in range(height):
        raw.append(0)
        for x in range(width):
            if x % 128 < 3 or y % 128 < 3:
                rgb = (220, 235, 240)
            elif abs(y - height // 2) < 5:
                rgb = (255, 195, 65)
            else:
                base = colors[x // 512]
                factor = .55 + .45 * (1 - abs(y - height / 2) / (height / 2))
                rgb = tuple(int(c * factor) for c in base)
            raw.extend(rgb)

    def chunk(kind, data):
        return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind + data))

    output = Path(__file__).resolve().parents[2] / 'www/space/assets/demo-panorama.png'
    output.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!2I5B', width, height, 8, 2, 0, 0, 0))
                       + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))
    print(f'Generated {width}x{height} diagnostic panorama')


if __name__ == '__main__':
    generate()
