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

3. Carbon push buttons (e.g. the Finder Go-to-Folder dialog's
   Cancel/Go) draw their titles through ``HIThemeDrawTextBox`` with
   ThemeFontID 105 (kThemePushButtonFont); Tiger's HIServices
   returns no shadow style for it.  A third cave wraps
   ``HIThemeDrawTextBox`` itself: for fontID 105 it clears any theme
   style, sets the same fitted shadow (offset (0,-2), blur 2.0,
   alpha 0.28 -- fitted against Puma's Go-dialog buttons), calls
   the original body, and clears the shadow.  All other font IDs
   (menu titles handled by cave 1, menu items, labels, window
   titles) tail through untouched, so menus/labels are unchanged.
   The entry word (`stmw r25,...`) is replaced by a plain branch
   to the cave; the body is entered at +4, which skips its stmw,
   so the cave saves r25-r31 in its own frame and restores them
   after every body call (the body's epilogue would otherwise
   restore garbage), and keeps the caller LR in a frame slot.

4. Tiger draws windows with a toolbar (including Finder) through the
   Metal/unified-toolbar frame path (``HIWindowFrameView`` structure
   kind 1/2), which paints opaque Metal textures instead of the
   translatable Aqua titlebar.  Puma 10.1 uses the standard Aqua frame
   (structure kind 0), where the shared pxm#2004/2005 titlebar art
   composites over the desktop and the toolbar is pinstriped.
   ``HIWindowFrameView::RecalculateStructureKind`` is patched to always
   select structure kind 0, so Tiger window frames use the standard Aqua
   titlebar/toolbar path and the Puma-source Extras art applies to Finder
   and all other Carbon toolbar windows too.

5. The glyph rasterizer difference between 10.1 and 10.4 is handled by
   CoreGraphics/font resources; this tool only fixes the window frame
   style, menu chrome and text shadow.

6. HIToolbarView::LayoutChildrenSelf positions item views at bounds.y
   (row-start y 0), leaving 1px above Finder's toolbar buttons and 6px
   below inside the 31px toolbar band once the Puma titlebar/toolbar
   divider is drawn.  A header-padding cave adds 2.0 to the row-start y
   so the buttons sit centred (3px above / 3px below incl. shadow).

Usage:
  python3 tools/patch_hitoolbox_tiger.py --input HIToolbox-tiger \
      --output HIToolbox-patched
"""
from __future__ import annotations

import argparse
import hashlib
import struct

# Two security-updated Tiger 10.4.11 HIToolbox builds share identical __text;
# only Mach-O header metadata differs.
OUTPUT_BY_INPUT = {
    "b5ef577a795a6989822ff13f308caf1f": "d81bd900320d0a282fa9310ea27292eb",
    "a9a2b40c1e24a7ffbfc8fb2043f776fd": "7c8ad4850b1b5b79964337c370a58510",
}

TEXT_BASE = 0x932a5000
CAVE_VA = 0x932a6200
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

TITLE_BG_CALL = 0x932DD3D0  # bl __ThemeImageDraw (per-title bg tile)
CAVE2_VA = 0x932A6400  # selected-tile gate cave in header padding
CAVE2_FO = CAVE2_VA - TEXT_BASE  # 0x1400
THEME_IMAGE_DRAW = 0x932DD5C4
TITLE_BG_RETURN = 0x932DD3D4  # or. r21,r3,r3 after the tile call
DRAW_TEXT_SETUP = 0x932DD75C  # lwz r3,0xc4(r1) before HIThemeDrawTextBox
DRAW_TEXT_RETURN = 0x932DD774
HI_THEME_DRAW_TEXT_BOX = 0x932DDB54
STYLE_STUB = 0x93570300  # HIToolbox PIC stub -> CGContextSetStyle (security update)
STYLE_SLOT = 0xA32A6E9C  # __la_symbol_ptr for CGContextSetStyle
CG_SET_STYLE = 0x903D100C
# CoreGraphics entry points reached at runtime as *(STYLE_SLOT) + delta,
# so the preferred-load slide is handled.  VAs verified in Tiger 10.4.11
# CoreGraphics after the Dec 2026 security update (MD5 6bea71e715a5cf9a419174f49b940191).
CG_FUNCS = {
    "shadow_color": 0x90477E80,  # CGContextSetShadowWithColor
    "cs_create": 0x903BC4C8,  # CGColorSpaceCreateDeviceRGB
    "color_create": 0x903CF618,  # CGColorCreate
    "color_release": 0x903CA408,  # CGColorRelease
    "cs_release": 0x903CBE80,  # CGColorSpaceRelease
}
CG_DELTAS = {k: v - CG_SET_STYLE for k, v in CG_FUNCS.items()}

# Cave 3: HIThemeDrawTextBox wrapper for Carbon push-button text (fontID 105).
CAVE3_VA = 0x932A6500
CAVE3_FO = CAVE3_VA - TEXT_BASE
LIT3_VA = CAVE3_VA + 0x300
TEXT_BOX_ENTRY = 0x932DDB54  # _HIThemeDrawTextBox (first word: stmw r25,-0x1c(r1))
TEXT_BOX_BODY = TEXT_BOX_ENTRY + 4
# PIC stub VAs verified against the security-updated HIToolbox Mach-O
# indirect symbol table (the 2007 update reordered __picsymbolstub1).
STUB_SET_STYLE = STYLE_STUB  # __picsymbolstub1 _CGContextSetStyle (cave 1)
STUB_SHADOW_COLOR = 0x9356F380  # __picsymbolstub1 _CGContextSetShadowWithColor
STUB_CS_CREATE = 0x93572280  # _CGColorSpaceCreateDeviceRGB
STUB_COLOR_CREATE = 0x9356F3E0  # _CGColorCreate
STUB_COLOR_RELEASE = 0x93570320  # _CGColorRelease
STUB_CS_RELEASE = 0x9356F3C0  # _CGColorSpaceRelease
PUSH_BUTTON_FONT_ID = 105  # kThemePushButtonFont (HIPushButton::DrawSelf default)
BUTTON_SHADOW_ALPHA = 0.28  # fitted against Puma's Go-dialog Cancel button

# HIWindowFrameView::RecalculateStructureKind: force structure kind 0
# (standard Aqua frame) instead of kind 1/2 (Metal / unified toolbar).
# 0x932f818c: li r2,1  -> li r2,0 ; 0x932f8194: rlwinm r2,r4,... -> li r2,0
STRUCTURE_KIND_FORCE_SITES = {
    0x932F818C: 0x38400001,
    0x932F8194: 0x5482D7BC,
}
# HIToolbarView::LayoutChildrenSelf copies bounds.y into the row-start y
# (r1+0x54) used as every toolbar item view's frame y.  With the Puma
# titlebar/toolbar divider the stock offset leaves only 1px above the
# toolbar buttons vs 6px below; add 2px to centre them (3/3 incl. shadow).
TOOLBAR_Y_SITE = 0x93302C0C
TOOLBAR_Y_OLD = 0xD0010054  # stfs f0,0x54(r1)
TOOLBAR_Y_RETURN = 0x93302C10
CAVE4_VA = 0x932A6900
CAVE4_FO = CAVE4_VA - TEXT_BASE
LI_R2_ZERO = 0x38400000


def cave4_code() -> bytes:
    # Toolbar row y += 2.0f (f0 = bounds.y at TOOLBAR_Y_SITE).
    # Uses r0/f1 (dead at the site) and scratch 0x30(r1).
    fadds = 0xEC000000 | (0 << 21) | (0 << 16) | (1 << 11) | 42
    # PPC fadds fD,fA,fB: opcode 59, XO 42 -> fields fD=0,fA=0,fB=1
    words = [
        0x3C004000,          # lis r0,0x4000 (2.0f)
        _stw(0, 1, 0x30),    # stw r0,0x30(r1)
        _lfs(1, 1, 0x30),    # lfs f1,0x30(r1)
        fadds,               # fadds f0,f0,f1
        0xD0010054,          # stfs f0,0x54(r1)
        _b(CAVE4_VA + 20, TOOLBAR_Y_RETURN),
    ]
    return b"".join(struct.pack(">I", w) for w in words)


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


def _lhz(rD: int, rA: int, disp: int) -> int:
    return 0xA0000000 | (rD << 21) | (rA << 16) | (disp & 0xFFFF)


def _stmw(rS: int, rA: int, disp: int) -> int:
    return 0xBC000000 | (rS << 21) | (rA << 16) | (disp & 0xFFFF)


def _lmw(rD: int, rA: int, disp: int) -> int:
    return 0xB8000000 | (rD << 21) | (rA << 16) | (disp & 0xFFFF)


def _cmpwi(rA: int, si: int) -> int:
    return 0x2C000000 | (rA << 16) | (si & 0xFFFF)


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


def cave3_code() -> bytes:
    """Wrap HIThemeDrawTextBox: shadow only push-button text (fontID 105).

    Args at entry: r3 = CFString, r4 = rect, r5 = HIThemeTextInfo*,
    r6 = CGContext, r7 = orientation; LR = caller return (entry is a
    plain `b`, so LR is preserved).  The body is entered at +4, past
    its `stmw r25,...`; its epilogue restores r25-r31 from garbage
    stack slots, so this cave saves r25-r31 in its own frame and
    restores them after every body call, and keeps the caller LR in
    a frame slot (the body overwrites the usual 8(r1) slot).
    """
    frame = 0xC0
    a_text, a_rect, a_info, a_ctx, a_orient = 0x50, 0x54, 0x58, 0x5C, 0x60
    l_lr, l_cs, l_color, l_result = 0x64, 0x68, 0x6C, 0x70
    rgba = 0x74
    saved_r25 = 0x84  # r25..r31 at 0x84..0x9c
    words: list[int] = []
    labels: dict[str, int] = {}
    fixups: list[tuple[int, str, str]] = []

    def cur() -> int:
        return CAVE3_VA + 4 * len(words)

    def emit(w: int) -> None:
        words.append(w & 0xFFFFFFFF)

    def load_abs(rd: int, tgt: int) -> None:
        c = cur()
        emit(_bl(c, c + 4))
        emit(0x7C0802A6 | (rd << 21))  # mflr rd
        hi, lo = _ha_lo(tgt - (c + 4))
        emit(_addis(rd, rd, hi))
        emit(_addi(rd, rd, lo))

    def load_lit(reg: int, index: int, floating: bool = False) -> None:
        load_abs(11, LIT3_VA + index * 4)
        emit(_lfs(reg, 11, 0) if floating else _lwz(reg, 11, 0))

    def branch(kind: str, label: str) -> None:
        fixups.append((len(words), kind, label))
        emit(0)

    def restore_args() -> None:
        emit(_lwz(3, 1, a_text))
        emit(_lwz(4, 1, a_rect))
        emit(_lwz(5, 1, a_info))
        emit(_lwz(6, 1, a_ctx))
        emit(_lwz(7, 1, a_orient))

    def call_body() -> None:
        # Original args are already in r3-r7; call the body at +4 and
        # undo its garbage r25-r31 restore from our frame copies.
        emit(_bl(cur(), TEXT_BOX_BODY))
        emit(_stw(3, 1, l_result))
        emit(_lmw(25, 1, saved_r25))

    def label(name: str) -> None:
        labels[name] = cur()

    label("entry")
    emit(0x7C0802A6)  # mflr r0
    emit(_stw(0, 1, 8))
    emit(0x9421FF40)  # stwu r1,-0xc0(r1)
    emit(_lwz(0, 1, frame + 8))
    emit(_stw(0, 1, l_lr))  # caller LR (body overwrites the 8(r1) slot)
    for off, reg in ((a_text, 3), (a_rect, 4), (a_info, 5), (a_ctx, 6), (a_orient, 7)):
        emit(_stw(reg, 1, off))
    emit(_stmw(25, 1, saved_r25))  # save r25-r31 before any body call
    # if (!textinfo || fontID != kThemePushButtonFont) goto skip
    emit(_lwz(5, 1, a_info))
    emit(_cmpwi(5, 0))
    branch("beq", "skip")
    emit(_lhz(0, 5, 8))
    emit(_cmpwi(0, PUSH_BUTTON_FONT_ID))
    branch("bne", "skip")
    # CGContextSetStyle(ctx, NULL)
    emit(_lwz(3, 1, a_ctx))
    emit(_addi(4, 0, 0))
    emit(_bl(cur(), STUB_SET_STYLE))
    # cs = CGColorSpaceCreateDeviceRGB(); rgba {0,0,0,alpha}
    emit(_bl(cur(), STUB_CS_CREATE))
    emit(_stw(3, 1, l_cs))
    emit(_addi(3, 0, 0))
    emit(_stw(3, 1, rgba))
    emit(_stw(3, 1, rgba + 4))
    emit(_stw(3, 1, rgba + 8))
    load_lit(1, 3, floating=True)  # alpha (literal index 3)
    emit(0xD0210000 | (rgba + 12))  # stfs f1,rgba+12(r1)
    # color = CGColorCreate(cs, rgba); CGColorSpaceRelease(cs)
    emit(_lwz(3, 1, l_cs))
    emit(_addi(4, 1, rgba))
    emit(_bl(cur(), STUB_COLOR_CREATE))
    emit(_stw(3, 1, l_color))
    emit(_lwz(3, 1, l_cs))
    emit(_bl(cur(), STUB_CS_RELEASE))
    # CGContextSetShadowWithColor(ctx, {dx,dy}, blur, color)
    emit(_lwz(3, 1, a_ctx))
    load_lit(4, 0)  # dx
    load_lit(5, 1)  # dy
    load_lit(1, 2, floating=True)  # blur
    emit(_lwz(7, 1, l_color))
    emit(_bl(cur(), STUB_SHADOW_COLOR))
    restore_args()
    call_body()
    # Clear shadow (blur 0; colour argument then irrelevant), release colour.
    emit(_lwz(3, 1, a_ctx))
    emit(_addi(4, 0, 0))
    emit(_addi(5, 0, 0))
    load_lit(1, 4, floating=True)  # blur = 0.0
    emit(_addi(7, 0, 0))
    emit(_bl(cur(), STUB_SHADOW_COLOR))
    emit(_lwz(3, 1, l_color))
    emit(_bl(cur(), STUB_COLOR_RELEASE))
    branch("b", "done")
    label("skip")
    restore_args()
    call_body()
    label("done")
    emit(_lwz(3, 1, l_result))
    emit(_lwz(0, 1, l_lr))
    emit(_addi(1, 1, frame))
    emit(0x7C0803A6)  # mtlr r0
    emit(0x4E800020)  # blr

    for idx, kind, lab in fixups:
        c = CAVE3_VA + 4 * idx
        t = labels[lab]
        if kind == "b":
            w = _b(c, t)
        elif kind == "bne":
            w = 0x40820000 | (((t - c) >> 2 & 0x3FFF) << 2)
        elif kind == "beq":
            w = 0x41820000 | (((t - c) >> 2 & 0x3FFF) << 2)
        else:
            raise ValueError(kind)
        words[idx] = w
    code = b"".join(struct.pack(">I", w) for w in words)
    assert CAVE3_VA + len(code) <= LIT3_VA, len(code)
    code += b"\0" * (LIT3_VA - (CAVE3_VA + len(code)))
    code += b"".join(
        struct.pack(">f", v)
        for v in (SHADOW_DX, SHADOW_DY, SHADOW_BLUR, BUTTON_SHADOW_ALPHA, 0.0)
    )
    return code


def patch(data: bytes) -> bytes:
    got = md5_bytes(data)
    if got not in OUTPUT_BY_INPUT:
        raise SystemExit(
            f"Unexpected Tiger 10.4.11 HIToolbox MD5 {got} "
            f"(expected one of {list(OUTPUT_BY_INPUT)})"
        )
    expected_final = OUTPUT_BY_INPUT[got]
    code = cave_code()
    code2 = cave2_code()
    code3 = cave3_code()
    code4 = cave4_code()
    out = bytearray(data)
    if out[CAVE_FO : CAVE_FO + len(code)] != b"\0" * len(code):
        raise SystemExit("HIToolbox header padding cave is not empty")
    if out[CAVE2_FO : CAVE2_FO + len(code2)] != b"\0" * len(code2):
        raise SystemExit("HIToolbox header padding cave2 is not empty")
    if out[CAVE3_FO : CAVE3_FO + len(code3)] != b"\0" * len(code3):
        raise SystemExit("HIToolbox header padding cave3 is not empty")
    if out[CAVE4_FO : CAVE4_FO + len(code4)] != b"\0" * len(code4):
        raise SystemExit("HIToolbox header padding cave4 is not empty")
    if out[TEXT_BOX_ENTRY - TEXT_BASE : TEXT_BOX_ENTRY - TEXT_BASE + 4] != struct.pack(">I", 0xBF21FFE4):
        raise SystemExit("Unexpected bytes at HIThemeDrawTextBox entry (want stmw r25,-0x1c(r1))")
    if out[TITLE_BG_CALL - TEXT_BASE : TITLE_BG_CALL - TEXT_BASE + 4] != b"\x48\x00\x01\xf5":
        raise SystemExit("Unexpected bytes at per-title background call")
    if out[DRAW_TEXT_SETUP - TEXT_BASE : DRAW_TEXT_SETUP - TEXT_BASE + 4] != b"\x80\x61\x00\xc4":
        raise SystemExit("Unexpected bytes at DrawTextTitle setup")

    out[CAVE_FO : CAVE_FO + len(code)] = code
    out[CAVE2_FO : CAVE2_FO + len(code2)] = code2
    out[CAVE3_FO : CAVE3_FO + len(code3)] = code3
    out[CAVE4_FO : CAVE4_FO + len(code4)] = code4
    fo = TOOLBAR_Y_SITE - TEXT_BASE
    if struct.unpack_from(">I", out, fo)[0] != TOOLBAR_Y_OLD:
        raise SystemExit(f"Unexpected bytes at HIToolbox {TOOLBAR_Y_SITE:#x}")
    struct.pack_into(">I", out, fo, _b(TOOLBAR_Y_SITE, CAVE4_VA))

    # Route the per-title tile draw through the gate cave (draws only
    # for the selected title); following or./bne stay intact.
    fo = TITLE_BG_CALL - TEXT_BASE
    out[fo : fo + 4] = struct.pack(">I", _bl(TITLE_BG_CALL, CAVE2_VA))

    # Redirect DrawTextTitle setup into the scoped-shadow cave.
    fo = DRAW_TEXT_SETUP - TEXT_BASE
    out[fo : fo + 4] = struct.pack(">I", _b(DRAW_TEXT_SETUP, CAVE_VA))

    # Wrap HIThemeDrawTextBox entry for Carbon push-button text (fontID 105).
    fo = TEXT_BOX_ENTRY - TEXT_BASE
    out[fo : fo + 4] = struct.pack(">I", _b(TEXT_BOX_ENTRY, CAVE3_VA))

    # Use the standard Aqua frame (kind 0) for Metal/unified-toolbar windows
    # (Finder etc), matching Puma's titlebar/toolbar layout.
    for va, expected in STRUCTURE_KIND_FORCE_SITES.items():
        fo = va - TEXT_BASE
        got = struct.unpack_from(">I", out, fo)[0]
        if got != expected:
            raise SystemExit(
                f"Unexpected bytes at HIToolbox {va:#x}: {got:#x} (want {expected:#x})"
            )
        struct.pack_into(">I", out, fo, LI_R2_ZERO)

    patched = bytes(out)
    got = md5_bytes(patched)
    if got != expected_final:
        raise SystemExit(f"Patched HIToolbox MD5 {got} (expected {expected_final})")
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
