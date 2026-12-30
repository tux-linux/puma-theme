#!/usr/bin/env python3
r"""Give Tiger's selected Spotlight item and popup flat Puma blue pinstripes.

Tiger draws the selected Spotlight status item from
``MDSearchWidget_Pressed-1/6.tiff`` and the Spotlight popup/menu blue
background from ``MDSearchBar-1/6.tiff`` (a 16x31 blue gradient tile),
plus ``MD0-0-{Left,Middle,Right}-1/6.tiff``.  All use Tiger's smooth
vertical blue gradient.

Puma 10.1's selected-menu Aqua blue (``pxm#2063`` Menu Item Selected
Fill) is a FLAT blue with a 4-row pinstripe rhythm and no gradient:

    (52,108,190), (56,113,192), (52,108,190), (44,97,185)

This tool replaces those backgrounds with the exact flat Puma rows.
For the pressed status item, the white magnifying-glass circle/Q pixels
are taken from ``MDSearchWidget_Normal-1/6.tiff`` (after
``build_search_widget_tiger.py``), which has no blue halo around the
circle, so the icon sits cleanly on flat pinstripes like the Apple logo.

Usage:
  python3 tools/build_search_spotlight_tiger.py \
      --resources DIR --out DIR
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from build_search_widget_tiger import BLUE_RIGHT, PUMA_BLUE_ROWS, PUMA_CORNER, PUMA_ROWS, build_widget  # noqa: E402

# Puma pxm#2063 (Menu Item Selected Fill) row colours, period 4.
PUMA_BLUE_ROWS = [
    (52, 108, 190),
    (56, 113, 192),
    (52, 108, 190),
    (44, 97, 185),
]

ORIG_MD5 = {
    "MDSearchWidget_Pressed-1.tiff": "e50af95b3de9f7036568a80c4063307f",
    "MDSearchWidget_Pressed-6.tiff": "766ae89a7cc2fc40915bcf77b6cc567f",
    "MDSearchBar-1.tiff": "3aec592dedc180201dff8016a894ab52",
    "MDSearchBar-6.tiff": None,  # filled from original below
    "MD0-0-Left-1.tiff": "2fd50ee271af23053f2fa8c892c017c6",
    "MD0-0-Middle-1.tiff": "2fd50ee271af23053f2fa8c892c017c6",
    "MD0-0-Right-1.tiff": "2fd50ee271af23053f2fa8c892c017c6",
    "MD0-0-Left-6.tiff": "ee4e4d2d756b01cb299da4adbd301d6b",
    "MD0-0-Middle-6.tiff": "ee4e4d2d756b01cb299da4adbd301d6b",
    "MD0-0-Right-6.tiff": "ee4e4d2d756b01cb299da4adbd301d6b",
}


def flat_rows(size: tuple[int, int], inactive: bool) -> Image.Image:
    w, h = size
    out = Image.new("RGBA", (w, h))
    p = out.load()
    for y in range(h):
        if inactive:
            # Desaturated Puma pinstripes for inactive state.
            r, g, b = PUMA_BLUE_ROWS[y % 4]
            v = int(round(0.30 * r + 0.59 * g + 0.11 * b))
            color = (v, v + 2, v + 6)
        else:
            color = PUMA_BLUE_ROWS[y % 4]
        for x in range(w):
            p[x, y] = (*color, 255)
    return out


def pressed_widget(src_orig: Image.Image, size: tuple[int, int], inactive: bool) -> Image.Image:
    """Selected Spotlight item: flat blue pinstripes + flat white disc/blue Q.

    Blue pinstripes span x=0..33 (matching the popup/search menu boundary),
    normal menu pinstripes x=34..45 plus the rounded screen corner.  The
    disc and Q are drawn at 8x supersampling with soft 1-2 px antialiasing
    and flat interior fills (no gradient halo).
    """
    from PIL import ImageDraw, ImageFilter

    w, h = size
    out = Image.new("RGBA", (w, h))
    op = out.load()
    for y in range(h):
        blue = PUMA_BLUE_ROWS[y % 4]
        if inactive:
            r, g, b = blue
            v = int(round(0.30 * r + 0.59 * g + 0.11 * b))
            blue = (v, v + 2, v + 6)
        gray = PUMA_ROWS[y % len(PUMA_ROWS)]
        for x in range(w):
            op[x, y] = (*(blue if x < BLUE_RIGHT else (gray, gray, gray)), 255)
        if y < 6:
            for i, v in enumerate(PUMA_CORNER[y]):
                if 40 + i < w:
                    op[40 + i, y] = (v, v, v, 255)

    # 8x supersampled disc + Q masks for smooth antialiasing.
    S = 8
    sp = src_orig.convert("RGBA").load()
    disc_m = Image.new("L", (w * S, h * S), 0)
    ImageDraw.Draw(disc_m).ellipse((8 * S, 2 * S, 25 * S, 19 * S), fill=255)
    disc_a = disc_m.resize((w, h), Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.175)).load()

    # Q glyph coverage from the original white-Q-vs-blue-disk luminance,
    # upscaled and softly antialiased (flat white / flat blue interiors).
    q = Image.new("L", (w, h), 0)
    qp = q.load()
    for y in range(1, min(h - 1, 21)):
        for x in range(7, min(w - 1, 27)):
            lum = sum(sp[x, y][:3]) / 3.0
            t = max(0.0, min(1.0, (lum - 105.0) / 150.0))
            t = max(0.0, min(1.0, (t - 0.39) / 0.22))
            qp[x, y] = int(round(t * 255))
    q_a = q.resize((w * S, h * S), Image.BICUBIC).filter(
        ImageFilter.GaussianBlur(2.75)
    ).resize((w, h), Image.LANCZOS).load()

    PUMA_Q_BLUE = (52, 108, 190)
    for y in range(h):
        for x in range(w):
            a = disc_a[x, y] / 255.0
            if a == 0:
                continue
            t = q_a[x, y] / 255.0
            fill = tuple(255 * (1 - t) + PUMA_Q_BLUE[c] * t for c in range(3))
            pin = op[x, y][:3]
            op[x, y] = (
                *[int(round(pin[c] * (1 - a) + fill[c] * a)) for c in range(3)],
                255,
            )
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--resources", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    # Original Tiger search bar inactive TIFF MD5 (used for verification).
    bar6_data = (args.resources / "MDSearchBar-6.tiff").read_bytes()
    ORIG_MD5["MDSearchBar-6.tiff"] = hashlib.md5(bar6_data).hexdigest()

    def normal_path(name: str) -> Path:
        p = args.resources / name
        if p.exists():
            return p
        return args.resources / ("SearchWidgetNormal1" if name.endswith("-1.tiff") else "SearchWidgetNormal6")
    orig1 = Image.open(normal_path("MDSearchWidget_Normal-1.tiff"))
    orig6 = Image.open(normal_path("MDSearchWidget_Normal-6.tiff"))

    for name, expected in ORIG_MD5.items():
        src = args.resources / name
        data = src.read_bytes()
        got = hashlib.md5(data).hexdigest()
        if got != expected:
            raise SystemExit(f"Unexpected {name} MD5 {got} (expected {expected})")
        im = Image.open(src).convert("RGBA")
        inactive = name.endswith("-6.tiff")
        if name.startswith("MDSearchWidget_Pressed-1"):
            out = pressed_widget(orig1, im.size, False)
        elif name.startswith("MDSearchWidget_Pressed-6"):
            out = pressed_widget(orig6, im.size, True)
        else:
            out = flat_rows(im.size, inactive)
        dst = args.out / name
        out.save(dst, format="TIFF")
        print(f"Wrote {dst} (MD5 {hashlib.md5(dst.read_bytes()).hexdigest()})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
