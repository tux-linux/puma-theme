#!/usr/bin/env python3
r"""Match Puma's vertical/horizontal scrollbar thumb draw phases in Jaguar.

Puma's 10.1 LayoutEngine works in CoreGraphics bottom-up coordinates, while
Jaguar's 10.2 LayoutEngine switched to top-left coordinates and only flips
rectangles locally in DrawPartCG.  As a result two pieces of track drawing
that depend on coordinate orientation disagree with Puma even with identical
layout resources and thumb geometry:

1. ``CalculateSubIDCG`` (flags & 8 animated/static frame selection) computes
   the frame index from the bottom-up difference ``part.top - bounds.top``.
   Jaguar used the top-down equivalent ``bounds.bottom - part.bottom``, giving
   off-by-one cap frames (13/6 instead of 14/5 on the vertical thumb).

2. ``CalculateSubIDCG`` (flags & 4 pattern phase) computes the phase from
   ``bounds.top - part.top`` rather than ``part.bottom - bounds.bottom``.

3. For active patterned fills (state-data flags bit 2, e.g. the scrollbar
   thumb fill tile), Puma's anchor-2 placement offsets the tile origin by
   ``rect.h - imageH`` (the active fill tile is shorter than the part rect),
   while other anchor-2 users (the 26 px cap artwork and inactive static
   parts) keep the top-aligned destination ``rect.y``.  We emulate Puma's
   observed result by calling GetPixMapListHeight and adding the positive
   difference only when the state-data flags have bit 2 set.

This script applies the changes on top of the layout-geometry patch
(``tools/patch_hitoolbox_layout.py``).

Usage:
  python3 tools/patch_hitoolbox_track.py \
      --input HIToolbox-layout-patched --output HIToolbox-patched
"""

from __future__ import annotations

import argparse
import hashlib
import struct

EXPECTED_MD5 = "f2e445a982d505e3232dd401bfb5c7fe"
TEXT_BASE = 0x92BA0000
CAVE = 0x92BA0F80

CALC_SUBID_COND = 0x92BB97D4
CALC_SUBID_ADD1 = 0x92BB9844
CALC_SUBID_SUBF = 0x92BB9848
CALC_SUBID_FADD1 = 0x92BB9920
CALC_SUBID_FADD2 = 0x92BB9928
CALC_SUBID_FSUB = 0x92BB992C
ANCHOR2_BRANCH = 0x92BA58D8
GET_WIDTH_STUB = 0x92BC2D98
GET_HEIGHT_STUB = 0x92BC419C
ANCHOR_COMMON = 0x92BA5A20

# The layout patch installed a 40-byte floor trampoline at 0x92ba0f24.
# The anchor-2 replacement starts separately at 0x92ba0f80 and is ~176 bytes.
CAVE_LEN = 176


def _off(addr: int) -> int:
    return addr - TEXT_BASE


def _words(*values: int) -> bytes:
    return struct.pack(f">{len(values)}I", *values)


def _d(op: int, rt: int, ra: int, imm: int) -> int:
    return (op << 26) | (rt << 21) | (ra << 16) | (imm & 0xFFFF)


def _lfs(ft: int, ra: int, imm: int) -> int:
    return _d(48, ft, ra, imm)


def _lfd(ft: int, ra: int, imm: int) -> int:
    return _d(50, ft, ra, imm)


def _stfs(fs: int, ra: int, imm: int) -> int:
    return _d(52, fs, ra, imm)


def _stw(rs: int, ra: int, imm: int) -> int:
    return _d(36, rs, ra, imm)


def _lwz(rt: int, ra: int, imm: int) -> int:
    return _d(32, rt, ra, imm)


def _addis(rt: int, ra: int, imm: int) -> int:
    return _d(15, rt, ra, imm)


def _li(rt: int, imm: int) -> int:
    return _d(14, rt, 0, imm)


def _lis(rt: int, imm: int) -> int:
    return _addis(rt, 0, imm)


def _xoris(ra: int, rs: int, imm: int) -> int:
    return (27 << 26) | (rs << 21) | (ra << 16) | (imm & 0xFFFF)


def _andi_dot(ra: int, rs: int, imm: int) -> int:
    return (28 << 26) | (rs << 21) | (ra << 16) | (imm & 0xFFFF)


def _fp(op: int, fd: int, fa: int, fb: int, low: int) -> int:
    return (op << 26) | (fd << 21) | (fa << 16) | (fb << 11) | low


def _fadds(fd: int, fa: int, fb: int) -> int:
    return _fp(59, fd, fa, fb, 0x2A)


def _fsubs(fd: int, fa: int, fb: int) -> int:
    return _fp(59, fd, fa, fb, 0x28)


def _fsub(fd: int, fa: int, fb: int) -> int:
    return _fp(63, fd, fa, fb, 0x28)


def _frsp(fd: int, fb: int) -> int:
    return _fp(63, fd, 0, fb, 0x18)


def _fcmpu(fa: int, fb: int) -> int:
    return (63 << 26) | (fa << 16) | (fb << 11)


def _or(ra: int, rs: int, rb: int) -> int:
    return (31 << 26) | (rs << 21) | (ra << 16) | (rb << 11) | (444 << 1)


def _subf(rd: int, ra: int, rb: int) -> int:
    return (31 << 26) | (rd << 21) | (ra << 16) | (rb << 11) | (40 << 1)


def _b(addr: int, target: int) -> int:
    return (18 << 26) | ((target - addr) & 0x03FFFFFC)


def _bl(addr: int, target: int) -> int:
    return (18 << 26) | ((target - addr) & 0x03FFFFFC) | 1


def _bc(addr: int, target: int, bo: int, bi: int) -> int:
    disp = ((target - addr) >> 2) & 0x3FFF
    return (16 << 26) | (bo << 21) | (bi << 16) | (disp << 2)


def _anchor2_cave() -> bytes:
    """Replacement for DrawPartCG's anchor-2 branch (x=right, y=top)."""
    ins: list[int] = []

    def emit(w: int) -> None:
        ins.append(w)

    def at() -> int:
        return CAVE + len(ins) * 4

    # dest.x = rect.x + rect.w - imageW
    emit(_lfs(31, 1, 0xA0))
    emit(_lfs(0, 1, 0xA8))
    emit(_fadds(31, 31, 0))
    emit(_lwz(3, 1, 0xE4))
    emit(_bl(at(), GET_WIDTH_STUB))
    emit(_xoris(3, 3, 0x8000))
    emit(_lis(0, 0x4330))
    emit(_stw(3, 1, 0xDC))
    emit(_addis(9, 31, 0x30))
    emit(_stw(0, 1, 0xD8))
    emit(_lfd(13, 9, -0x57E8))
    emit(_lfd(0, 1, 0xD8))
    emit(_fsub(0, 0, 13))
    emit(_frsp(0, 0))
    emit(_fsubs(31, 31, 0))
    emit(_stfs(31, 1, 0x90))

    # Only active animated/pattern fills (state-data flags & 4) get the
    # bottom-anchored Puma offset; otherwise dest.y = rect.y as in Jaguar.
    emit(_lwz(0, 30, 0))
    emit(_andi_dot(0, 0, 4))
    branch_idx = len(ins)
    emit(0)  # bne -> shift path, patched below
    emit(_lfs(0, 1, 0xA4))
    emit(_stfs(0, 1, 0x94))
    emit(_b(at(), ANCHOR_COMMON))
    shift_addr = at()
    ins[branch_idx] = _bc(CAVE + branch_idx * 4, shift_addr, 4, 2)

    # dest.y = rect.y + max(0, rect.h - imageH)
    emit(_lfs(30, 1, 0xAC))
    emit(_lwz(3, 1, 0xE4))
    emit(_bl(at(), GET_HEIGHT_STUB))
    emit(_xoris(3, 3, 0x8000))
    emit(_lis(0, 0x4330))
    emit(_stw(3, 1, 0xDC))
    emit(_addis(9, 31, 0x30))
    emit(_stw(0, 1, 0xD8))
    emit(_lfd(13, 9, -0x57E8))
    emit(_lfd(0, 1, 0xD8))
    emit(_fsub(0, 0, 13))
    emit(_frsp(0, 0))
    emit(_fsubs(30, 30, 0))
    emit(_li(0, 0))
    emit(_stw(0, 1, 0xD8))
    emit(_lfs(12, 1, 0xD8))
    emit(_lfs(0, 1, 0xA4))
    emit(_fcmpu(30, 12))
    skip_idx = len(ins)
    emit(0)  # ble -> skip add, patched below
    emit(_fadds(0, 0, 30))
    skip_addr = at()
    ins[skip_idx] = _bc(CAVE + skip_idx * 4, skip_addr, 4, 1)
    emit(_stfs(0, 1, 0x94))
    emit(_b(at(), ANCHOR_COMMON))
    return _words(*ins)


def patch(data: bytes) -> bytes:
    md5 = hashlib.md5(data).hexdigest()
    if md5 != EXPECTED_MD5:
        raise SystemExit(
            f"Input is not the layout-patched Jaguar 10.2 HIToolbox "
            f"(MD5 {md5}, expected {EXPECTED_MD5})"
        )

    out = bytearray(data)

    def check_word(addr: int, expected: int) -> None:
        got = struct.unpack_from(">I", out, _off(addr))[0]
        if got != expected:
            raise SystemExit(
                f"Unexpected instruction at {addr:#x}: {got:#010x}, "
                f"expected {expected:#010x}"
            )

    # -- CalculateSubIDCG: use Puma's bottom-up coordinate expressions --
    check_word(CALC_SUBID_COND, 0x7D604A14)  # add r11,r0,r9
    check_word(CALC_SUBID_ADD1, 0x7D204A14)  # add r9,r0,r9
    check_word(CALC_SUBID_SUBF, 0x7D295850)  # subf r9,r9,r11
    check_word(CALC_SUBID_FADD1, 0xEC00602A)  # fadds f0,f0,f12
    check_word(CALC_SUBID_FADD2, 0xEDAD582A)  # fadds f13,f13,f11
    check_word(CALC_SUBID_FSUB, 0xEC006828)  # fsubs f0,f0,f13

    # flags&8 negative-state frame: part.y - bounds.y
    out[_off(CALC_SUBID_COND):_off(CALC_SUBID_COND) + 4] = _words(_or(11, 0, 0))
    out[_off(CALC_SUBID_ADD1):_off(CALC_SUBID_ADD1) + 4] = _words(_or(9, 0, 0))
    out[_off(CALC_SUBID_SUBF):_off(CALC_SUBID_SUBF) + 4] = _words(_subf(9, 11, 9))

    # flags&4 negative-state phase: bounds.y - part.y
    out[_off(CALC_SUBID_FADD1):_off(CALC_SUBID_FADD1) + 4] = _words(0x60000000)
    out[_off(CALC_SUBID_FADD2):_off(CALC_SUBID_FADD2) + 4] = _words(0x60000000)
    old = struct.unpack_from(">I", out, _off(CALC_SUBID_FSUB))[0]
    swapped = (old & ~((31 << 16) | (31 << 11))) | (13 << 16)
    out[_off(CALC_SUBID_FSUB):_off(CALC_SUBID_FSUB) + 4] = _words(swapped)

    # -- DrawPartCG anchor-2 branch -> cave --
    if out[_off(CAVE):_off(CAVE) + CAVE_LEN] != b"\x00" * CAVE_LEN:
        raise SystemExit("Anchor trampoline cave is not empty")
    branch_word = struct.unpack_from(">I", out, _off(ANCHOR2_BRANCH))[0]
    if branch_word & 0xFC000000 != 0x40000000:
        raise SystemExit("Unexpected anchor-2 branch instruction")
    bo = (branch_word >> 21) & 0x1F
    bi = (branch_word >> 16) & 0x1F
    out[_off(ANCHOR2_BRANCH):_off(ANCHOR2_BRANCH) + 4] = _words(
        _bc(ANCHOR2_BRANCH, CAVE, bo, bi)
    )
    cave = _anchor2_cave()
    if len(cave) != CAVE_LEN:
        raise SystemExit(f"Unexpected cave length {len(cave)}")
    out[_off(CAVE):_off(CAVE) + len(cave)] = cave
    return bytes(out)


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Example:\n"
            "  python3 tools/patch_hitoolbox_layout.py \\\n"
            "      --input HIToolbox-jaguar --output HIToolbox-layout\n"
            "  python3 tools/patch_hitoolbox_track.py \\\n"
            "      --input HIToolbox-layout --output HIToolbox-patched\n"
        ),
    )
    ap.add_argument(
        "--input",
        required=True,
        metavar="PATH",
        help="HIToolbox input already patched by patch_hitoolbox_layout.py (MD5 f2e445a982d505e3232dd401bfb5c7fe)",
    )
    ap.add_argument(
        "--output",
        required=True,
        metavar="PATH",
        help="output path for the fully patched HIToolbox binary",
    )
    args = ap.parse_args()

    data = open(args.input, "rb").read()
    patched = patch(data)
    open(args.output, "wb").write(patched)
    print(f"Wrote {args.output} ({len(patched)} bytes)")
    print(f"MD5 {hashlib.md5(patched).hexdigest()}")
    print(f"  CalculateSubIDCG: bottom-up frame/phase expressions at "
          f"{CALC_SUBID_COND:#x} and {CALC_SUBID_SUBF:#x}")
    print(f"  DrawPartCG anchor2: {ANCHOR2_BRANCH:#x} -> cave {CAVE:#x}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
