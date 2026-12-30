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
from build_search_widget_tiger import PUMA_CORNER, PUMA_ROWS, build_widget  # noqa: E402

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


def pressed_widget(normal_pinstriped: Image.Image, size: tuple[int, int], inactive: bool) -> Image.Image:
    """Flat Puma blue pinstripes + clean Q icon + rounded top-right corner.

    No blue gradient square or gradient halo: the blue background is the
    exact flat Puma pxm#2063 pinstripe rows.  The white circle / blue Q
    pixels come from the normal pinstriped widget (no leftover blue halo),
    and the 6x6 rounded top-right screen corner is preserved from
    PUMA_CORNER (same as build_search_widget_tiger.py) so the selected
    item never paints over the menu bar's rounded corner.
    """
    out = Image.new("RGBA", size)
    op = out.load()
    np_ = normal_pinstriped.convert("RGBA").load()
    w, h = size
    for y in range(h):
        gray_bg = PUMA_ROWS[y % len(PUMA_ROWS)]
        blue = PUMA_BLUE_ROWS[y % 4]
        if inactive:
            r, g, b = blue
            v = int(round(0.30 * r + 0.59 * g + 0.11 * b))
            blue = (v, v + 2, v + 6)
        for x in range(w):
            p = np_[x, y]
            if x < 34 and max(abs(p[0] - gray_bg), abs(p[1] - gray_bg), abs(p[2] - gray_bg)) > 3:
                op[x, y] = p  # clean white circle / blue Q
            else:
                op[x, y] = (*blue, 255)
        # Rounded top-right menu-bar corner (same pixels as normal widget).
        for y2, row in enumerate(PUMA_CORNER):
            if y2 < h:
                for i, v in enumerate(row):
                    if 40 + i < w:
                        op[40 + i, y2] = (v, v, v, 255)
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

    import io
    def normal_path(name: str) -> Path:
        p = args.resources / name
        if p.exists():
            return p
        return args.resources / ("SearchWidgetNormal1" if name.endswith("-1.tiff") else "SearchWidgetNormal6")
    normal1 = Image.open(io.BytesIO(build_widget(normal_path("MDSearchWidget_Normal-1.tiff"), "normal1")))
    normal6 = Image.open(io.BytesIO(build_widget(normal_path("MDSearchWidget_Normal-6.tiff"), "normal6")))

    for name, expected in ORIG_MD5.items():
        src = args.resources / name
        data = src.read_bytes()
        got = hashlib.md5(data).hexdigest()
        if got != expected:
            raise SystemExit(f"Unexpected {name} MD5 {got} (expected {expected})")
        im = Image.open(src).convert("RGBA")
        inactive = name.endswith("-6.tiff")
        if name.startswith("MDSearchWidget_Pressed-1"):
            out = pressed_widget(normal1, im.size, False)
        elif name.startswith("MDSearchWidget_Pressed-6"):
            out = pressed_widget(normal6, im.size, True)
        else:
            out = flat_rows(im.size, inactive)
        dst = args.out / name
        out.save(dst, format="TIFF")
        print(f"Wrote {dst} (MD5 {hashlib.md5(dst.read_bytes()).hexdigest()})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
