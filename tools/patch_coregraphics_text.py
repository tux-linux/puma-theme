#!/usr/bin/env python3
r"""Make Jaguar's CoreGraphics use unquantized 8-bit glyph bitmaps.

Jaguar's libCGATS asks CGFontShouldQuantize() which glyph bitmap path to use
(plain vs. quantized).  The quantized path renders glyphs at a coarser
subpixel phase grid, which is visibly different from Puma's 10.1 text
rendering.  Puma's text matches Jaguar's *plain* 8-bit path exactly.

The 10.2 CoreGraphics function is a 10-instruction leaf that fills optional
out parameters and ends with `li r3, 1; blr`.  Changing only that return to
`li r3, 0` forces the plain path while preserving the out-parameter writes.

Usage:
  python3 tools/patch_coregraphics_text.py --input CoreGraphics-jaguar --output CoreGraphics-patched
"""

from __future__ import annotations

import argparse
import hashlib

EXPECTED_MD5 = "3f1cdac45fe22f5bbf323938aa1b81e4"
# __TEXT vmaddr is 0x936f0000, file offset is 0, so file offset == addr - base.
LI_R3_1_ADDR = 0x9372C2F0
FILE_OFF = LI_R3_1_ADDR - 0x936F0000  # 0x3c2f0


def patch(data: bytes) -> bytes:
    md5 = hashlib.md5(data).hexdigest()
    if md5 != EXPECTED_MD5:
        raise SystemExit(
            f"Input is not the expected Jaguar 10.2 CoreGraphics binary "
            f"(MD5 {md5}, expected {EXPECTED_MD5})"
        )
    old = data[FILE_OFF:FILE_OFF + 4]
    # li r3, 1  == 0x38600001 on big-endian PowerPC
    if old != b"\x38\x60\x00\x01":
        raise SystemExit(f"Unexpected bytes at {FILE_OFF:#x}: {old.hex()}")
    out = bytearray(data)
    out[FILE_OFF:FILE_OFF + 4] = b"\x38\x60\x00\x00"  # li r3, 0
    return bytes(out)


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "--input",
        required=True,
        metavar="PATH",
        help="pristine Jaguar 10.2 CoreGraphics binary (MD5 3f1cdac45fe22f5bbf323938aa1b81e4)",
    )
    ap.add_argument(
        "--output",
        required=True,
        metavar="PATH",
        help="output path for the patched CoreGraphics binary",
    )
    args = ap.parse_args()
    data = open(args.input, "rb").read()
    patched = patch(data)
    open(args.output, "wb").write(patched)
    print(f"Wrote {args.output} ({len(patched)} bytes)")
    print(f"MD5 {hashlib.md5(patched).hexdigest()}")
    print(f"Patched CGFontShouldQuantize return at {LI_R3_1_ADDR:#x} (file {FILE_OFF:#x}): li r3,1 -> li r3,0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
