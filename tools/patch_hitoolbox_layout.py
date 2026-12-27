#!/usr/bin/env python3
r"""Match Puma's slider/scrollbar geometry in Jaguar's HIToolbox.

Two small layout differences were identified between Puma 10.1 and Jaguar
10.2:

1. ``GetTrackLayoutID`` (medium slider): Jaguar hardcodes a 21.0 px minimum
   thumb width for plain (non-pointing) sliders, while Puma uses the theme
   ``tinf`` values (19 px horizontal / 20 px vertical).  The 2 px difference
   changes slider travel.  The branch is forced to always use the existing
   orientation/theme-value path.

2. ``GetThumbWidth`` (proportional scrollbars): Jaguar rounds the computed
   thumb width with ``ceilf``; Puma truncates the float to a SInt16 (floor
   for positive values).  This makes Jaguar's thumb one pixel too wide.
   The call is redirected to a small trampoline that computes
   ``floorf(x) = -ceilf(-x)`` using the existing ``ceilf`` stub.

The trampoline uses a normal PPC frame: LR is saved at 8(r1) before the
stack is decremented, and a 32-byte frame gives the called function a valid
linkage area.

Usage:
  python3 tools/patch_hitoolbox_layout.py --input HIToolbox-jaguar --output HIToolbox-patched
"""

from __future__ import annotations

import argparse
import hashlib
import struct

EXPECTED_MD5 = "41507d933ed53beca1bf28f9e58eb3f8"
TEXT_BASE = 0x92BA0000

GET_TRACK_LAYOUT_ID = 0x92BDE484  # addi r9,r9,-1 -> li r9,0
GET_THUMB_WIDTH_CALL = 0x92BE1B94  # bl ceilf -> bl trampoline
CEILF_STUB = 0x92E0600C
TRAMPOLINE = 0x92BA0F24  # zero padding in __TEXT before __text


def _off(addr: int) -> int:
    return addr - TEXT_BASE


def _bl(addr: int, target: int) -> bytes:
    disp = (target - addr) & 0x03FFFFFC
    return struct.pack(">I", 0x48000001 | disp)


def _words(*values: int) -> bytes:
    """Pack big-endian 32-bit PowerPC instruction words."""
    return struct.pack(f">{len(values)}I", *values)


def patch(data: bytes) -> bytes:
    md5 = hashlib.md5(data).hexdigest()
    if md5 != EXPECTED_MD5:
        raise SystemExit(
            f"Input is not the expected Jaguar 10.2 HIToolbox binary "
            f"(MD5 {md5}, expected {EXPECTED_MD5})"
        )

    out = bytearray(data)

    if out[_off(GET_TRACK_LAYOUT_ID):_off(GET_TRACK_LAYOUT_ID) + 4] != b"\x39\x29\xff\xff":
        raise SystemExit("Unexpected bytes at GetTrackLayoutID patch site")
    if out[_off(GET_THUMB_WIDTH_CALL):_off(GET_THUMB_WIDTH_CALL) + 4] != b"\x48\x22\x44\x79":
        raise SystemExit("Unexpected bytes at GetThumbWidth call site")
    if out[_off(TRAMPOLINE):_off(TRAMPOLINE) + 40] != b"\x00" * 40:
        raise SystemExit("Trampoline padding area is not empty")

    cave = TRAMPOLINE
    tramp = (
        _words(
            0x7C0802A6,  # mflr r0
            0x90010008,  # stw r0,8(r1)
            0x9421FFE0,  # stwu r1,-32(r1)
            0xFC20F850,  # fneg f1,f31
        )
        + _bl(cave + 16, CEILF_STUB)  # bl ceilf stub
        + _words(
            0xFC200850,  # fneg f1,f1
            0x38210020,  # addi r1,r1,32
            0x80010008,  # lwz r0,8(r1)
            0x7C0803A6,  # mtlr r0
            0x4E800020,  # blr
        )
    )
    out[_off(cave):_off(cave) + len(tramp)] = tramp
    out[_off(GET_THUMB_WIDTH_CALL):_off(GET_THUMB_WIDTH_CALL) + 4] = _bl(
        GET_THUMB_WIDTH_CALL, cave
    )
    out[_off(GET_TRACK_LAYOUT_ID):_off(GET_TRACK_LAYOUT_ID) + 4] = _words(
        0x39200000  # li r9,0
    )
    return bytes(out)


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "The output is ready to feed to tools/patch_hitoolbox_track.py.\n"
        ),
    )
    ap.add_argument(
        "--input",
        required=True,
        metavar="PATH",
        help="pristine Jaguar 10.2 HIToolbox binary (MD5 41507d933ed53beca1bf28f9e58eb3f8)",
    )
    ap.add_argument(
        "--output",
        required=True,
        metavar="PATH",
        help="output path for the layout-patched HIToolbox binary",
    )
    args = ap.parse_args()

    data = open(args.input, "rb").read()
    patched = patch(data)
    open(args.output, "wb").write(patched)
    print(f"Wrote {args.output} ({len(patched)} bytes)")
    print(f"MD5 {hashlib.md5(patched).hexdigest()}")
    print(f"  GetTrackLayoutID: {GET_TRACK_LAYOUT_ID:#x} addi r9,r9,-1 -> li r9,0")
    print(f"  GetThumbWidth:    {GET_THUMB_WIDTH_CALL:#x} bl ceilf -> bl {TRAMPOLINE:#x} (floor trampoline)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
