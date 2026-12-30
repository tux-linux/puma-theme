#!/usr/bin/env python3
r"""Replace Tiger Spotlight's glossy Aqua menu-bar widget with Puma pinstripes.

Tiger's SystemUIServer loads ``/System/Library/CoreServices/Search.bundle`` for
the Spotlight menu extra.  Its normal status-item images are 46x22 TIFFs
(``MDSearchWidget_Normal-1.tiff`` active and ``Normal-6.tiff`` inactive) that
draw a glossy Aqua-style white capsule around the Spotlight icon.

This tool keeps the original Spotlight icon pixels from each Tiger TIFF but
replaces the capsule background with Puma's pinstriped menu-bar rows (and
rounded top-right corner), so the unselected Spotlight item has NO blue
background and sits directly on the Puma menu bar.  The selected/pressed
state (blue pinstripes + flat white disc / blue Q) is built by
``tools/build_search_spotlight_tiger.py``.

Usage:
  python3 tools/build_search_widget_tiger.py \
      --normal1 MDSearchWidget_Normal-1.tiff \
      --normal6 MDSearchWidget_Normal-6.tiff \
      --out1 MDSearchWidget_Normal-1.tiff \
      --out6 MDSearchWidget_Normal-6.tiff
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from PIL import Image

ORIG_MD5 = {
    "normal1": "81200a66537bc0cf1c78a3d1b721e844",
    "normal6": "007c102e773d7238b5a8c09e73e8e79b",
}

# Puma 10.1 menu bar rows (grayscale values from Puma's 10.1 screen capture at
# 1920x1200), top to bottom including the bottom border rows.
PUMA_ROWS = [
    233, 255, 255, 250, 233, 250, 255, 250,
    233, 250, 255, 250, 233, 250, 255, 250,
    233, 250, 255, 250, 212, 117,
]

# Rounded top-right corner pixels (6x6) from Puma's menu bar edge, screen
# columns 1914..1919, rows 0..5.
PUMA_CORNER = [
    [234, 183, 112, 29, 0, 0],
    [255, 255, 255, 176, 57, 0],
    [255, 255, 255, 255, 176, 29],
    [250, 250, 250, 250, 254, 112],
    [233, 233, 233, 233, 233, 185],
    [250, 250, 250, 250, 250, 237],
]

PUMA_BLUE_ROWS = [
    (52, 108, 190), (56, 113, 192), (52, 108, 190), (44, 97, 185),
]
BLUE_RIGHT = 34  # flat blue pinstripe background width in the selected widget


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def build_widget(src_path: Path, key: str) -> bytes:
    raw = src_path.read_bytes()
    got = md5_bytes(raw)
    if got != ORIG_MD5[key]:
        raise SystemExit(
            f"Unexpected Tiger Search widget MD5 {got} (expected {ORIG_MD5[key]})"
        )
    src = Image.open(src_path).convert("RGBA")
    if src.size != (46, 22):
        raise SystemExit(f"Unexpected Search widget size {src.size}")
    sp = src.load()

    out = Image.new("RGBA", (46, 22))
    op = out.load()
    # Puma pinstripe background (no blue for the unselected item).
    for y in range(22):
        v = PUMA_ROWS[y]
        for x in range(46):
            op[x, y] = (v, v, v, 255)
    # Rounded top-right menu-bar corner.
    for y, row in enumerate(PUMA_CORNER):
        for i, v in enumerate(row):
            op[40 + i, y] = (v, v, v, 255)

    # Preserve the default Tiger Spotlight icon pixels unchanged.
    for y in range(1, 21):
        bg = sp[0, y][:3]
        for x in range(7, 27):
            p = sp[x, y]
            if (
                abs(p[0] - bg[0]) > 1
                or abs(p[1] - bg[1]) > 1
                or abs(p[2] - bg[2]) > 1
            ):
                op[x, y] = p
    from io import BytesIO

    buf = BytesIO()
    out.save(buf, format="TIFF")
    return buf.getvalue()


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Builds the unselected Spotlight status item on Puma menu-bar\n"
            "pinstripes with the default Tiger icon (no blue background).\n"
        ),
    )
    ap.add_argument(
        "--normal1",
        required=True,
        metavar="PATH",
        help="pristine Tiger MDSearchWidget_Normal-1.tiff",
    )
    ap.add_argument(
        "--normal6",
        required=True,
        metavar="PATH",
        help="pristine Tiger MDSearchWidget_Normal-6.tiff",
    )
    ap.add_argument("--out1", required=True, metavar="PATH", help="output active TIFF")
    ap.add_argument("--out6", required=True, metavar="PATH", help="output inactive TIFF")
    args = ap.parse_args()

    outputs = [
        (args.normal1, "normal1", args.out1),
        (args.normal6, "normal6", args.out6),
    ]
    for src, key, dst in outputs:
        data = build_widget(Path(src), key)
        Path(dst).parent.mkdir(parents=True, exist_ok=True)
        Path(dst).write_bytes(data)
        print(f"Wrote {dst} ({len(data)} bytes, MD5 {md5_bytes(data)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
