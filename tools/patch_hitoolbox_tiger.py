#!/usr/bin/env python3
r"""Match Puma's menu-bar text background and shadow in Tiger 10.4.11 HIToolbox.

Tiger's menu bar differs from Puma in three ways:

1. ``_HIThemeDrawMenuTitleInternal`` paints a per-title background tile
   (pxm#2029 / pxm#2062) in addition to the full menu-bar pinstripe
   background, producing faint vertical lines between titles.  A tiny
   gate cave now draws that tile only for the selected title (image ID
   80, pxm#2062 -- Puma's blue gradient pill, transplanted by
   ``build_extras_tiger.py``) and returns success without drawing for
   normal titles (image ID 79), removing the lines while restoring
   Puma's blue selected-title pill.

2. ``HIMenuBarView::DrawTextTitle`` draws every title (including the bold
   application name) through ``HIThemeDrawTextBox`` with no drop shadow.
   Tiger's HIServices CGStyle shadow path cannot be used for the bold app
   name: returning any CGStyle for that font makes the title disappear.
   Instead, a small PIC PPC code cave in the Mach-O header padding clears any
   theme CGStyle, sets a soft shadow with ``CGContextSetShadowWithColor``,
   calls ``HIThemeDrawTextBox``, and clears the shadow immediately afterwards
   so it cannot affect the menu-bar background or subsequent titles.  The
   shadow parameters were fitted pixel-by-pixel against Puma's menu bar
   (the cave context is y-flipped, so -2.0 draws 2 px downward): offset
   (0, -2), blur 2.0, black alpha 0.16 for regular titles.  Puma's bold
   application name carries a disproportionately stronger shadow (about
   2.6x the regular below-glyph darkness, vs ~1.4x from glyph ink mass
   alone), so the cave reads the title font ID from the HIThemeTextInfo
   struct (halfword at +8; measured app name = 109, regular titles = 100)
   and uses alpha 0.34 when it is >= 105.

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
PATCHED_MD5 = "81d5fe8fdd343e7d594f364979e7efc0"

TEXT_BASE = 0x93293000
CAVE_VA = 0x93294200
CAVE_FO = CAVE_VA - TEXT_BASE  # 0x1200
LIT_VA = CAVE_VA + 0x180
R31 = CAVE_VA + 36  # mflr r31 site (after entry font-ID capture)

# Shadow fitted against Puma's menu bar (flipped context: dy -2 is downward).
SHADOW_DX = 0.0
SHADOW_DY = -2.0
SHADOW_BLUR = 2.0
SHADOW_ALPHA = 0.16
SHADOW_ALPHA_BOLD = 0.34
BOLD_FONT_ID_MIN = 105  # measured: app name 109, regular titles 100

TITLE_BG_CALL = 0x932CB3D0  # bl __ThemeImageDraw (per-title bg tile)
CAVE2_VA = 0x93294400  # selected-tile gate cave in header padding
CAVE2_FO = CAVE2_VA - TEXT_BASE  # 0x1400
THEME_IMAGE_DRAW = 0x932CB5C4
TITLE_BG_RETURN = 0x932CB3D4  # or. r21,r3,r3 after the tile call
DRAW_TEXT_SETUP = 0x932CB75C  # lwz r3,0xc4(r1) before HIThemeDrawTextBox
DRAW_TEXT_RETURN = 0x932CB774
HI_THEME_DRAW_TEXT_BOX = 0x932CBB54
STYLE_STUB = 0x9355E300  # HIToolbox PIC stub -> CGContextSetStyle
STYLE_SLOT = 0xA3294E9C  # __la_symbol_ptr for CGContextSetStyle
CG_SET_STYLE = 0x903D110C
# CoreGraphics entry points reached at runtime as *(STYLE_SLOT) + delta,
# so the preferred-load slide is handled.  VAs verified in Tiger 10.4.11
# CoreGraphics (1.258.77).
CG_FUNCS = {
    "shadow_color": 0x90477EC4,  # CGContextSetShadowWithColor
    "cs_create": 0x903BC5C8,  # CGColorSpaceCreateDeviceRGB
    "color_create": 0x903CF718,  # CGColorCreate
    "color_release": 0x903CA508,  # CGColorRelease
    "cs_release": 0x903CBF80,  # CGColorSpaceRelease
}
CG_DELTAS = {k: v - CG_SET_STYLE for k, v in CG_FUNCS.items()}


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
    slot_hi, slot_lo = _ha_lo(STYLE_SLOT - R31)
    words: list[int] = []

    def emit(w: int) -> None:
        words.append(w)

    def load_lit(reg: int, index: int, *, floating: bool = False) -> None:
        hi, lo = _ha_lo(LIT_VA + index * 4 - R31)
        emit(_addis(6, 31, hi))
        emit(_lfs(reg, 6, lo) if floating else _lwz(reg, 6, lo))

    def call_func(key: str) -> None:
        # Runtime target = *(STYLE_SLOT) + delta from CGContextSetStyle.
        d = CG_DELTAS[key]
        emit(_lwz(12, 1, 0x58))
        emit(_addis(12, 12, (d + 0x8000) >> 16 & 0xFFFF))
        emit(_addi(12, 12, (d - (((d + 0x8000) >> 16 & 0xFFFF) << 16)) & 0xFFFF))
        emit(_mtctr(12))
        emit(0x4E800421)  # bctrl

    emit(0x7C0802A6)  # mflr r0
    emit(0x90010008)  # stw r0,8(r1)
    emit(0x9421FFA0)  # stwu r1,-0x60(r1)
    emit(0xA11D0008)  # lhz r8,8(r29) -- title font ID from HIThemeTextInfo
    emit(_stw(8, 1, 0x34))  # save font ID on our frame
    emit(_mr(3, 28))  # CGContextSetStyle(ctx, NULL) clears style + binds slot
    emit(0x38800000)  # li r4,0
    emit(_bl(CAVE_VA + len(words) * 4, STYLE_STUB))
    emit(0x429F0005)  # bdnzl .+4 (PIC LR)
    emit(0x7FE802A6)  # mflr r31 (r31 = CAVE_VA + 36 = R31)
    emit(_addis(12, 31, slot_hi))
    emit(_addi(12, 12, slot_lo))
    emit(_lwz(12, 12, 0))  # runtime CGContextSetStyle
    emit(_stw(12, 1, 0x58))  # frame slot for the call_func base

    # cs = CGColorSpaceCreateDeviceRGB()
    call_func("cs_create")
    emit(_stw(3, 1, 0x50))
    # rgba components {0,0,0,alpha} at 0x40(r1); alpha branch on font ID.
    emit(0x38800000)  # li r3,0
    emit(_stw(3, 1, 0x40))
    emit(_stw(3, 1, 0x44))
    emit(_stw(3, 1, 0x48))
    emit(_lwz(8, 1, 0x34))
    emit(0x2C080000 | BOLD_FONT_ID_MIN)  # cmpwi r8,BOLD_FONT_ID_MIN
    blt_pos = len(words)
    emit(0)  # blt regular (patched below)
    load_lit(1, 5, floating=True)  # bold alpha
    emit(0xD021004C)  # stfs f1,0x4c(r1)
    b_pos = len(words)
    emit(0)  # b end (patched below)
    words[blt_pos] = 0x41800000 | (
        (((CAVE_VA + len(words) * 4 - (CAVE_VA + blt_pos * 4)) >> 2) & 0x3FFF) << 2
    )
    load_lit(1, 3, floating=True)  # regular alpha
    emit(0x90010008)  # placeholder, overwritten with stfs below
    words[b_pos] = _b(CAVE_VA + b_pos * 4, CAVE_VA + len(words) * 4)
    words[-1] = 0xD021004C  # stfs f1,0x4c(r1)

    # color = CGColorCreate(cs, &rgba at 0x40(r1))
    emit(_lwz(3, 1, 0x50))
    emit(_addi(4, 1, 0x40))
    call_func("color_create")
    emit(_stw(3, 1, 0x54))
    # CGColorSpaceRelease(cs)
    emit(_lwz(3, 1, 0x50))
    call_func("cs_release")

    # CGContextSetShadowWithColor(ctx, {dx,dy} in r4/r5, blur f1, color r7)
    emit(_mr(3, 28))
    load_lit(4, 0)  # dx
    load_lit(5, 1)  # dy
    load_lit(1, 2, floating=True)  # blur
    emit(_lwz(7, 1, 0x54))
    call_func("shadow_color")

    # Original HIMenuBarView::DrawTextTitle setup (r1 is +0x60 from caller)
    emit(_lwz(3, 1, 0x124))  # CFStringRef at 0xc4(r1_caller)
    emit(_mr(4, 27))
    emit(_mr(5, 29))
    emit(_mr(6, 28))
    emit(0x38E00000)  # li r7,0
    emit(_bl(CAVE_VA + len(words) * 4, HI_THEME_DRAW_TEXT_BOX))

    # Clear shadow (blur 0; colour argument is then irrelevant).
    emit(_mr(3, 28))
    emit(0x38800000)  # li r4,0
    emit(0x38A00000)  # li r5,0
    load_lit(1, 4, floating=True)  # blur = 0.0
    emit(0x38C00000)  # li r6,0
    call_func("shadow_color")
    # Release the shadow colour.
    emit(_lwz(3, 1, 0x54))
    call_func("color_release")
    emit(0x38210060)  # addi r1,r1,0x60
    emit(_b(CAVE_VA + len(words) * 4 + 4, DRAW_TEXT_RETURN))

    assert CAVE_VA + len(words) * 4 <= LIT_VA
    code = b"".join(struct.pack(">I", w) for w in words)
    code += b"\0" * (LIT_VA - (CAVE_VA + len(words) * 4))
    code += b"".join(
        struct.pack(">f", v)
        for v in (SHADOW_DX, SHADOW_DY, SHADOW_BLUR, SHADOW_ALPHA, 0.0, SHADOW_ALPHA_BOLD)
    )
    return code


def cave2_code() -> bytes:
    # Gate for __ThemeImageDraw in _HIThemeDrawMenuTitleInternal:
    # r3 holds the theme image ID (79 normal, 80 selected) on entry and
    # LR still points at TITLE_BG_RETURN.  Draw only for 80 (tail call
    # via 26-bit b: the bc range is too short from the header padding);
    # otherwise return 0 immediately.
    words = [
        0x2C030050,  # cmpwi r3,80
        0x40820008,  # bne skip (+8)
        _b(CAVE2_VA + 8, THEME_IMAGE_DRAW),
        0x38600000,  # skip: li r3,0
        _b(CAVE2_VA + 16, TITLE_BG_RETURN),
    ]
    return b"".join(struct.pack(">I", w) for w in words)


def patch(data: bytes) -> bytes:
    got = md5_bytes(data)
    if got != EXPECTED_MD5:
        raise SystemExit(
            f"Unexpected Tiger 10.4.11 HIToolbox MD5 {got} "
            f"(expected {EXPECTED_MD5})"
        )
    code = cave_code()
    code2 = cave2_code()
    out = bytearray(data)
    if out[CAVE_FO : CAVE_FO + len(code)] != b"\0" * len(code):
        raise SystemExit("HIToolbox header padding cave is not empty")
    if out[CAVE2_FO : CAVE2_FO + len(code2)] != b"\0" * len(code2):
        raise SystemExit("HIToolbox header padding cave2 is not empty")
    if out[TITLE_BG_CALL - TEXT_BASE : TITLE_BG_CALL - TEXT_BASE + 4] != b"\x48\x00\x01\xf5":
        raise SystemExit("Unexpected bytes at per-title background call")
    if out[DRAW_TEXT_SETUP - TEXT_BASE : DRAW_TEXT_SETUP - TEXT_BASE + 4] != b"\x80\x61\x00\xc4":
        raise SystemExit("Unexpected bytes at DrawTextTitle setup")

    out[CAVE_FO : CAVE_FO + len(code)] = code
    out[CAVE2_FO : CAVE2_FO + len(code2)] = code2

    # Route the per-title tile draw through the gate cave (draws only
    # for the selected title); following or./bne stay intact.
    fo = TITLE_BG_CALL - TEXT_BASE
    out[fo : fo + 4] = struct.pack(">I", _bl(TITLE_BG_CALL, CAVE2_VA))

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
