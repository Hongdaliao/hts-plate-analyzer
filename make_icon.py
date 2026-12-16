# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""生成程序图标：384 孔板网格 + 少量高亮孔，简洁、在 16px 下仍可辨认。"""
from __future__ import annotations

import math
import os

from PIL import Image, ImageDraw

S = 256
BG = (255, 255, 255, 0)
ACCENT = (29, 111, 214, 255)
HIT = (192, 57, 43, 255)
DIM = (176, 186, 199, 255)


def make(size: int = S) -> Image.Image:
    img = Image.new("RGBA", (size, size), BG)
    d = ImageDraw.Draw(img)

    # 圆角底板（深蓝）
    r = int(size * 0.22)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=r, fill=(24, 43, 74, 255))

    # 12 列 × 8 行的小孔（视觉上代表 384 的 16×24）
    cols, rows = 8, 6
    pad = size * 0.16
    gw = size - 2 * pad
    step = gw / cols
    dot = step * 0.46
    hits = {(1, 1), (3, 2), (5, 4), (6, 1)}
    for j in range(rows):
        for i in range(cols):
            cx = pad + step * (i + 0.5)
            cy = pad + step * (j + 0.5)
            color = HIT if (i, j) in hits else (
                (236, 241, 249, 255) if (i + j) % 3 == 0 else (120, 150, 190, 255))
            rr = dot / 2 * (1.35 if (i, j) in hits else 1.0)
            d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=color)
    return img


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    out = os.path.join(here, "assets")
    os.makedirs(out, exist_ok=True)
    big = make(256)
    png = os.path.join(out, "icon.png")
    big.save(png)
    ico = os.path.join(out, "app.ico")
    big.save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                         (128, 128), (256, 256)])
    print("wrote", png, ico)


if __name__ == "__main__":
    main()
