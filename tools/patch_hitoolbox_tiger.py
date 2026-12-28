#!/usr/bin/env python3
r"""Match Puma's menu-bar text background and shadow in Tiger 10.4.11 HIToolbox.

Tiger's menu bar differs from Puma in three ways:

1. ``_HIThemeDrawMenuTitleInternal`` paints a per-title background tile
   (pxm#2029 / pxm#2062) in addition to the full menu-bar pinstripe
   background, producing faint vertical lines between titles.  Skipping that
   per-title tile removes the lines while leaving the full pinstripe
   background and selected-menu highlight intact.

2. ``HIMenuBarView::DrawTextTitle`` draws every title (including the bold
   application name) through ``HIThemeDrawTextBox`` with no drop shadow.
   Tiger's HIServices CGStyle shadow path cannot be used for the bold app
   name: returning any CGStyle for that font makes the title disappear.
   Instead, a small PIC PPC code cave in the Mach-O header padding clears any
   theme CGStyle, sets a Puma-like soft shadow with ``CGContextSetShadow``
   (offset 0.5, -1.0; blur 1.5; Quartz's default black/0.333 shadow colour),
   calls ``HIThemeDrawTextBox``, and clears the shadow immediately afterwards
   so it cannot affect the menu-bar background or subsequent titles.

3. The glyph rasterizer difference between 10.1 and 10.4 is handled by
   CoreGraphics/font resources; this tool only fixes the menu chrome and
   text shadow.

Usage:
  python3 tools/patch_hitoolbox_tiger.py --input HIToolbox-tiger \
      --output HIToolbox-patched
"""
from __future__ import annotations

import argparse
import hashlib
import struct

EXPECTED_MD5 = "8706f99eae369d53192ca61368e5ba71"
PATCHED_MD5 = "b6d2c303d37c723997c7a77c900ff802"

TEXT_BASE = 0x93293000
CAVE_VA = 0x93294200
CAVE_FO = CAVE_VA - TEXT_BASE  # 0x1200
LIT_VA = CAVE_VA + 0xC0

TITLE_BG_CALL = 0x932CB3D0  # bl __ThemeImageDraw (skip per-title bg)
DRAW_TEXT_SETUP = 0x932CB75C  # lwz r3,0xc4(r1) before HIThemeDrawTextBox
DRAW_TEXT_RETURN = 0x932CB774
HI_THEME_DRAW_TEXT_BOX = 0x932CBB54
STYLE_STUB = 0x9355E300  # HIToolbox PIC stub -> CGContextSetStyle
STYLE_SLOT = 0xA3294E9C  # __la_symbol_ptr for CGContextSetStyle
CG_SET_STYLE = 0x903D110C
CG_SET_SHADOW = 0x904D60F4
CG_SET_SHADOW_WITH_COLOR = 0x90477EC4
D_SHADOW = CG_SET_SHADOW - CG_SET_STYLE
D_SHADOW_COLOR = CG_SET_SHADOW_WITH_COLOR - CG_SET_STYLE


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def _b(fr: int, to: int) -> int:
    return 0x48000000 | ((to - fr) & 0x03FFFFFC)


def _bl(fr: int, to: int) -> int:
    return 0x48000001 | ((to - fr) & 0x03FFFFFC)


def _ha_lo(diff: int) -> tuple[int, int]:
    hi = (diff + 0x8000) >> 16
    return hi & 0xFFFF, (diff - (hi << 16)) & 0xFFFF


def _addis(rD: int, rA: int, imm: int) -> int:
    return 0x3C000000 | (rD << 21) | (rA << 16) | (imm & 0xFFFF)


def _addi(rD: int, rA: int, imm: int) -> int:
    return 0x38000000 | (rD << 21) | (rA << 16) | (imm & 0xFFFF)


def _lwz(rD: int, rA: int, disp: int) -> int:
    return 0x80000000 | (rD << 21) | (rA << 16) | (disp & 0xFFFF)


def _stw(rS: int, rA: int, disp: int) -> int:
    return 0x90000000 | (rS << 21) | (rA << 16) | (disp & 0xFFFF)


def _lfs(fD: int, rA: int, disp: int) -> int:
    return 0xC0000000 | (fD << 21) | (rA << 16) | (disp & 0xFFFF)


def _mr(rD: int, rS: int) -> int:
    return 0x7C000378 | (rS << 21) | (rD << 16) | (rS << 11)


def _mtctr(r: int) -> int:
    return 0x7C0903A6 | (r << 21)


def cave_code() -> bytes:
    r31 = CAVE_VA + 28
    slot_hi, slot_lo = _ha_lo(STYLE_SLOT - r31)
    d1_hi, d1_lo = _ha_lo(D_SHADOW)
    d2_hi, d2_lo = _ha_lo(D_SHADOW_COLOR)
    words: list[int] = []

    def emit(w: int) -> None:
        words.append(w)

    def load_lit(reg: int, index: int, *, floating: bool = False) -> None:
        hi, lo = _ha_lo(LIT_VA + index * 4 - r31)
        emit(_addis(6, 31, hi))
        emit(_lfs(reg, 6, lo) if floating else _lwz(reg, 6, lo))

    emit(0x7C0802A6)  # mflr r0
    emit(0x90010008)  # stw r0,8(r1)
    emit(0x9421FFA0)  # stwu r1,-0x60(r1)
    emit(_mr(3, 28))  # CGContextSetStyle(ctx, NULL) clears style + binds slot
    emit(0x38800000)  # li r4,0
    emit(_bl(CAVE_VA + len(words) * 4, STYLE_STUB))
    emit(0x429F0005)  # bdnzl .+4 (PIC LR)
    emit(0x7FE802A6)  # mflr r31 (r31 = CAVE_VA + 28)
    emit(_addis(12, 31, slot_hi))
    emit(_addi(12, 12, slot_lo))
    emit(_lwz(12, 12, 0))  # runtime CGContextSetStyle
    emit(_stw(12, 1, 0x50))  # keep on our frame (r25 belongs to caller)

    # CGContextSetShadow(ctx, CGSize(offsetX, offsetY) in r4/r5, blur in f1)
    emit(_lwz(12, 1, 0x50))
    emit(_addis(12, 12, d1_hi))
    emit(_addi(12, 12, d1_lo))
    emit(_mtctr(12))
    emit(_mr(3, 28))
    load_lit(4, 0)  # f2? no: CGSize.width passed in r4
    load_lit(5, 1)  # CGSize.height passed in r5
    load_lit(1, 2, floating=True)  # blur in f1
    emit(0x4E800421)  # bctrl

    # Original HIMenuBarView::DrawTextTitle setup (r1 is +0x60 from caller)
    emit(_lwz(3, 1, 0x124))  # CFStringRef at 0xc4(r1_caller)
    emit(_mr(4, 27))
    emit(_mr(5, 29))
    emit(_mr(6, 28))
    emit(0x38E00000)  # li r7,0
    emit(_bl(CAVE_VA + len(words) * 4, HI_THEME_DRAW_TEXT_BOX))

    # Clear shadow with CGContextSetShadowWithColor(ctx, {0,0}, 0, NULL)
    emit(_lwz(12, 1, 0x50))
    emit(_addis(12, 12, d2_hi))
    emit(_addi(12, 12, d2_lo))
    emit(_mtctr(12))
    emit(_mr(3, 28))
    emit(0x38800000)  # li r4,0
    emit(0x38A00000)  # li r5,0
    emit(0x38C00000)  # li r6,0
    load_lit(1, 3, floating=True)  # blur = 0.0
    emit(0x4E800421)  # bctrl
    emit(0x38210060)  # addi r1,r1,0x60
    emit(_b(CAVE_VA + len(words) * 4 + 4, DRAW_TEXT_RETURN))

    assert CAVE_VA + len(words) * 4 <= LIT_VA
    code = b"".join(struct.pack(">I", w) for w in words)
    code += b"\0" * (LIT_VA - (CAVE_VA + len(words) * 4))
    # Offset (0.5, -1.0) in a flipped menu-bar context draws down-right;
    # blur 1.5 gives Puma's soft gray shadow.
    code += b"".join(struct.pack(">f", v) for v in (0.5, -1.0, 1.5, 0.0))
    return code


def patch(data: bytes) -> bytes:
    got = md5_bytes(data)
    if got != EXPECTED_MD5:
        raise SystemExit(
            f"Unexpected Tiger 10.4.11 HIToolbox MD5 {got} "
            f"(expected {EXPECTED_MD5})"
        )
    code = cave_code()
    out = bytearray(data)
    if out[CAVE_FO : CAVE_FO + len(code)] != b"\0" * len(code):
        raise SystemExit("HIToolbox header padding cave is not empty")
    if out[TITLE_BG_CALL - TEXT_BASE : TITLE_BG_CALL - TEXT_BASE + 4] != b"\x48\x00\x01\xf5":
        raise SystemExit("Unexpected bytes at per-title background call")
    if out[DRAW_TEXT_SETUP - TEXT_BASE : DRAW_TEXT_SETUP - TEXT_BASE + 4] != b"\x80\x61\x00\xc4":
        raise SystemExit("Unexpected bytes at DrawTextTitle setup")

    out[CAVE_FO : CAVE_FO + len(code)] = code

    # Skip per-title background drawing (li r21,0; nop; nop).
    fo = TITLE_BG_CALL - TEXT_BASE
    out[fo : fo + 12] = struct.pack(">3I", 0x3AA00000, 0x60000000, 0x60000000)

    # Redirect DrawTextTitle setup into the scoped-shadow cave.
    fo = DRAW_TEXT_SETUP - TEXT_BASE
    out[fo : fo + 4] = struct.pack(">I", _b(DRAW_TEXT_SETUP, CAVE_VA))

    patched = bytes(out)
    got = md5_bytes(patched)
    if got != PATCHED_MD5:
        raise SystemExit(f"Patched HIToolbox MD5 {got} (expected {PATCHED_MD5})")
    return patched


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--input", required=True, metavar="PATH")
    ap.add_argument("--output", required=True, metavar="PATH")
    args = ap.parse_args()
    patched = patch(open(args.input, "rb").read())
    with open(args.output, "wb") as fh:
        fh.write(patched)
    print(f"Wrote {args.output} ({len(patched)} bytes)")
    print(f"MD5 {md5_bytes(patched)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
