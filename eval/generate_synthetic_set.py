"""Generate the 60-image, dependency-free FashionBench Mini fixture set.

The images are deliberately simple geometric garment cards. They validate the
evaluation plumbing and structured-output contract; they are not a substitute
for a representative street-fashion benchmark.
"""
from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path


ROOT = Path(__file__).resolve().parent
COLORS = {
    "Red": (173, 55, 58), "Blue": (59, 102, 131), "Green": (84, 119, 87),
    "Black": (42, 43, 42), "Cream": (220, 208, 183), "Pink": (190, 106, 132),
    "Orange": (193, 108, 53), "Purple": (112, 76, 127), "Yellow": (205, 164, 66),
    "Navy": (43, 61, 91), "White": (232, 230, 222), "Neutral": (147, 130, 112),
}


def inside_polygon(x: int, y: int, points: list[tuple[int, int]]) -> bool:
    inside = False
    j = len(points) - 1
    for i, (xi, yi) in enumerate(points):
        xj, yj = points[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def silhouette(garment: str) -> list[tuple[int, int]]:
    return {
        "Dress": [(108, 45), (148, 45), (166, 104), (214, 288), (42, 288), (90, 104)],
        "Jacket": [(91, 52), (115, 38), (141, 38), (165, 52), (227, 128), (190, 158), (166, 125), (172, 270), (84, 270), (90, 125), (66, 158), (29, 128)],
        "Coat": [(91, 48), (115, 35), (141, 35), (165, 48), (207, 130), (177, 148), (160, 112), (181, 294), (75, 294), (96, 112), (79, 148), (49, 130)],
        "Shirt": [(91, 55), (115, 39), (141, 39), (165, 55), (221, 127), (187, 153), (168, 126), (171, 242), (85, 242), (88, 126), (69, 153), (35, 127)],
        "Skirt": [(90, 70), (166, 70), (205, 281), (51, 281)],
        "Trousers": [(91, 55), (165, 55), (180, 285), (136, 285), (128, 146), (120, 285), (76, 285)],
    }[garment]


def write_png(path: Path, garment: str, color: str, striped: bool) -> None:
    width, height = 256, 320
    fg = COLORS[color]
    bg = tuple(min(245, int(channel * .18 + 205)) for channel in fg)
    poly = silhouette(garment)
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            if inside_polygon(x, y, poly):
                pixel = tuple(min(255, c + 28) for c in fg) if striped and (x // 10) % 2 else fg
            else:
                vignette = int(((x - 128) ** 2 + (y - 160) ** 2) ** .5 / 20)
                pixel = tuple(max(0, c - vignette) for c in bg)
            raw.extend((*pixel, 255))
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")
    path.write_bytes(png)


def main() -> None:
    labels = json.loads((ROOT / "labels.json").read_text(encoding="utf-8"))
    output = ROOT / "images"
    output.mkdir(exist_ok=True)
    for record in labels:
        expected = record["expected"]
        write_png(
            output / record["file"], expected["garment_type"][0], expected["color_palette"][0],
            expected["pattern"] == ["Striped"],
        )
    print(f"Generated {len(labels)} images in {output}")


if __name__ == "__main__":
    main()

