#!/usr/bin/env python3
r"""Restore Puma's text-shadow styles in Tiger 10.4.11 HIServices.

Tiger's HIServices font-style table zeros the shadow records used by menu
titles (font 100), window titles (104) and push buttons (105).  Puma drew
these with soft shadows.  Tiger's table uses 0x2c-byte records, with a
working shadow style record at index 7 (toolbar font) that can be copied as
a template.  This patch fills records 1, 3 and 4 with Puma's outsets and
style types, sets the shared type-2 shadow colour RGBA to black/0.85, and
adjusts the type-1 shadow alpha constant from 1.0 to 0.59765625 (Puma's
button shadow intensity).

Usage:
  python3 tools/patch_text_shadows_tiger.py --input HIServices-tiger \
      --output HIServices-patched
"""
from __future__ import annotations

import argparse
import hashlib
import struct
from pathlib import Path

EXPECTED_MD5 = "9cda9be142e6d52718a81555adc5fe78"
PATCHED_MD5 = "7d34556a669bfd54085ea90a270a587c"

TABLE_OFF = 0x58C60
REC_SIZE = 0x2C
SOURCE_REC = 7
OUTSETS = {
    1: (1, 2, 4, 2),  # font 100: menu title
    3: (1, 2, 3, 2),  # font 104: window title
    4: (1, 2, 4, 2),  # font 105: push button
}
STYLE_TYPE = {1: 2, 3: 2, 4: 1}  # 2 = black 0.85, 1 = black 0.60
COLOR_OFF = 0x58278
COLOR_RGBA = (0.0, 0.0, 0.0, 0.85)
ALPHA_OFF = 0x5FBC
ALPHA_CODE = 0x3C003F19  # lis r0,0x3f19


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def patch(data: bytes) -> bytes:
    got = md5_bytes(data)
    if got != EXPECTED_MD5:
        raise SystemExit(
            f"Unexpected Tiger 10.4.11 HIServices MD5 {got} "
            f"(expected {EXPECTED_MD5})"
        )
    source = data[
        TABLE_OFF + SOURCE_REC * REC_SIZE : TABLE_OFF + (SOURCE_REC + 1) * REC_SIZE
    ]
    if len(source) != REC_SIZE:
        raise SystemExit("HIServices too short for style table")
    out = bytearray(data)
    for index, outsets in OUTSETS.items():
        off = TABLE_OFF + index * REC_SIZE
        out[off : off + REC_SIZE] = source
        for i, value in enumerate(outsets):
            struct.pack_into(">H", out, off + i * 2, value)
        struct.pack_into(">I", out, off + 0x24, 7)
        struct.pack_into(">I", out, off + 0x28, STYLE_TYPE[index])
    out[COLOR_OFF : COLOR_OFF + 16] = struct.pack(">4f", *COLOR_RGBA)
    struct.pack_into(">I", out, ALPHA_OFF, ALPHA_CODE)
    patched = bytes(out)
    got = md5_bytes(patched)
    if got != PATCHED_MD5:
        raise SystemExit(
            f"Patched Tiger HIServices MD5 {got} (expected {PATCHED_MD5})"
        )
    return patched


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "--input",
        required=True,
        metavar="PATH",
        help="pristine Tiger 10.4.11 HIServices binary (MD5 9cda9be142e6d52718a81555adc5fe78)",
    )
    ap.add_argument(
        "--output",
        required=True,
        metavar="PATH",
        help="output path for the shadow-patched Tiger HIServices binary",
    )
    args = ap.parse_args()
    data = Path(args.input).read_bytes()
    patched = patch(data)
    Path(args.output).write_bytes(patched)
    print(f"Wrote {args.output} ({len(patched)} bytes)")
    print(f"MD5 {md5_bytes(patched)}")
    print(
        f"  Patched Tiger HIServices style records at {TABLE_OFF:#x} "
        f"(records 1, 3, 4) and shadow alpha at {ALPHA_OFF:#x}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
