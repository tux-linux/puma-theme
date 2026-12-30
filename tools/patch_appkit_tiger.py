#!/usr/bin/env python3
r"""Add Puma's push-button text shadow to Tiger 10.4.11 AppKit.

Puma 10.1 implements the Aqua push-button drop shadow in AppKit's
`-[NSButtonCell _setTextShadow]`; Tiger (like Jaguar) removed that
helper from NSButtonCell, so Cocoa buttons draw titles flat.
Jaguar's fix (`patch_appkit_jaguar.py`) wraps the two
`_drawCenteredVerticallyInRect:` calls in `drawInterior...`; Tiger's
`-[NSButtonCell drawTitle:withFrame:inView:]` is a thin wrapper all
title drawing funnels through, so this tool wraps that instead:

  * entry of `drawTitle:withFrame:inView:` branches to a PIC PPC
    cave in AppKit's Mach-O header padding;
  * if `-[self _hasImage]` is false and `-[self bezelStyle]` is
    non-zero (matching the title paths Puma's `_setTextShadow` is
    reached from; default-bezel buttons have no shadow in Puma),
    the cave saves the graphics state, sets a
    shadow with `CGContextSetShadowWithColor` (offset (0,-2), blur
    2.0, black alpha 0.37 -- fitted against Puma's button-title
    fringe), and calls the original method body;
  * the shadow is cleared by restoring the graphics state, so
    nothing else in the button (bezel, image) is affected;
  * selectors and the NSGraphicsContext class are read through
    AppKit's runtime-fixed __message_refs/__cls_refs cells, and the
    CoreGraphics/libobjc entry points through the __picsymbolstub1
    stubs, so the cave works under dyld slide.

In addition, the patch restores Puma/Jaguar tab geometry and art:
Tiger's NSTabView draws segmented pills (theme kind 138, no tab
overlap, flat selected tab) instead of Puma's raised foreground/
secondary tabs (kind 106, overlapping, selected tab taller).  The
patch changes the tab kind base in _drawThemeTab:withState:inRect:
from 138 to 106, restores _tabHeight's cached metrics to the Jaguar
values (_endTabWidth 12/10, _maxOverlap 5, _tabHeight 25/19), and
redirects the three theme-image fetches in _drawThemeTab through
cave entries that pass Jaguar-style arguments (subfield 0x200,
variation 1 for foreground kind 106, 0 for secondary kind 107; the
third fetch reuses the caps image, as Jaguar does).

In addition, the patch makes a held default push button render
Puma's dark pressed appearance: the rounded-bezel pulse path's
second-pair theme-image fetches are redirected through cave entries
that force part 1 (dark) unless the tint variation is 7 (inactive),
in which case the computed part is kept, so a default button that is
merely paused while another button is pressed still renders Puma's
light unselected appearance.

In addition, the patch forces NSWindow/NSSurface windows to be
non-opaque (alpha-capable) at the AppKit and CGS level, so Puma's
premultiplied translucent titlebar pxm art composites over the desktop
(the titlebar itself draws through HIToolbox/AppKit theme art whose
opaque parts remain opaque).

Calling conventions that matter (verified by breaking at the method
in gdb): `drawTitle:` is reached via objc_msgSend_stret, so at entry
r3 is the caller's return-value buffer, r4 is self, r5 is the
selector, r6 is the title object and r7..r10 are the frame rect.
r12 holds the IMP address itself (Mach-O PIC), which the body copies
to r31 and uses as its per-function base; the cave therefore saves
r12 at entry and restores it before calling the body.  The entry
word is replaced by a plain branch (not a link branch, so LR still
holds the caller's return address for the cave's own return), and
the body is entered at +4 (past its `mflr r0`); since the body
stores the r0 register as its saved return address, the cave
presets r0 to the instruction after the `bl` to the body.

Usage:
  python3 tools/patch_appkit_tiger.py \
      --input AppKit-tiger --output AppKit-patched
"""

from __future__ import annotations

import argparse
import hashlib
import struct

# Two security-updated Tiger 10.4.11 AppKit builds share identical __text;
# only Mach-O header metadata (UUID/timestamps/version) differs.
OUTPUT_BY_INPUT = {
    "fc21c17e608a4e81d9fc995e9340b76e": "1753e3c312bafe74e208e38969bb1ce8",
    "3a0b176dd3e8cea67364f9b3248088d0": "13fe14f30dba4bffc7c503f63a320cc0",
}

TEXT_VMADDR = 0x93789000
CAVE_VMADDR = 0x9378a280  # header padding zero run (file offset 0x1280)
CAVE_FO = CAVE_VMADDR - TEXT_VMADDR
TEXT_SECTION_FO = 0x1eb0  # __text starts here; cave must stay before it

DRAW_TITLE = 0x93826040  # -[NSButtonCell drawTitle:withFrame:inView:]
DRAW_TITLE_BODY = DRAW_TITLE + 4  # skip the entry mflr (cave is entered via b)

# PIC stub addresses in __picsymbolstub1 (verified against the security-
# updated Mach-O indirect symbol table: stub index -> undefined symbol name).
# The 2007 security update reordered these stubs; using the pre-update VAs
# made the shadow cave call the wrong functions and crashed Software Update
# in CGContextSetShadowWithColor/CGColorGetAlpha with a bogus CGColorRef.
STUB_MSGSEND = 0x93CCC9C0  # _objc_msgSend
STUB_SAVE_GSTATE = 0x93CCABC0  # _CGContextSaveGState
STUB_RESTORE_GSTATE = 0x93CCAD20  # _CGContextRestoreGState
STUB_SET_SHADOW_COLOR = 0x93CCE8A0  # _CGContextSetShadowWithColor
STUB_CS_CREATE = 0x93CCAE40  # _CGColorSpaceCreateDeviceRGB
STUB_COLOR_CREATE = 0x93CCAAA0  # _CGColorCreate (note: not 0x93CCCAA0 = NewSpeechChannel)
STUB_COLOR_RELEASE = 0x93CCA6C0  # _CGColorRelease
STUB_CS_RELEASE = 0x93CCA0C0  # _CGColorSpaceRelease

# __cls_refs / __message_refs cells (runtime-fixed by libobjc).
CLS_GRAPHICS_CONTEXT = 0xA37CD7F8  # NSGraphicsContext class ref
SEL_CURRENT_CONTEXT = 0xA37C2C58  # currentContext
SEL_GRAPHICS_PORT = 0xA37C2D08  # graphicsPort
SEL_HAS_IMAGE = 0xA37C45F8  # _hasImage
SEL_BEZEL_STYLE = 0xA37C3184  # bezelStyle

# Normal NSWindows are alpha-capable (CGS non-opaque, AppKit opaque flag
# clear) so Puma's premultiplied translucent titlebar art composites over
# the desktop.  IMPORTANT: do NOT patch -[NSWindow setOpaque:] (0x937CE2DC).
# SystemUIServer calls [menuBarWindow setOpaque:YES]; ignoring that argument
# makes the menu bar window alpha-capable and produces BLACK bars behind the
# volume/clock/Spotlight status items whenever the Clock widget grows
# (9:59 PM -> 10:00 PM, 3 -> 4 hour digits).  Leaving setOpaque: intact
# lets the menu bar stay opaque while normal windows remain translucent.
OPACITY_LI_R5_SITES = {
    0x937D413C: 0x54A50FFE,  # __NSSetWindowOpacity -> CGSSetWindowOpacity(...,0)
    0x9390B5B0: 0x54A50FFE,  # -[NSSurface setOpaque:] -> CGSSetWindowOpacity(...,0)
    0x9390B82C: 0x54A50FFE,  # -[NSSurface _createBackingStore] -> opacity 0
}
IS_OPAQUE_ENTRY = 0x937CDC38  # -[NSWindow isOpaque]: return 0
IS_OPAQUE_WORDS = (0x7C0802A6, 0xBFC1FFF8)
LI_R5_ZERO = 0x38A00000
LI_R3_ZERO = 0x38600000
LI_R4_ONE = 0x38800001
BLR_WORD = 0x4E800020

# Default pressed push-button variation: AppKit's default-button pulse path
# looks up theme image part 1 (Puma/Tiger state 3 = dark pressed) and then
# part `state` (state 1 = light pressed) over it, so both normal-pressed and
# default-pressed render identically light on Tiger when a default button is
# held.  Redirect the pulse path's second-pair fetches through cave entries
# C/D, which force part 1 unless the tint variation is 7 (inactive), keeping
# the dark pressed appearance for held default buttons while normal buttons
# stay light and a paused default button (variation 7, part 0) stays light
# unselected like Puma.  At the fetch sites r3=kind, r4=part/state,
# r6=tint variation (caps/wrapper A) or r5=tint variation (fill/wrapper B).
# NSTabView tab metrics/kind (see docstring): Tiger uses segmented tab
# kind 138 with _maxOverlap 0 and smaller end-tab widths/heights;
# restore Puma/Jaguar kind 106 and metrics.
TAB_WORD_SITES = {
    0x93996B8C: (0x3BDE008A, 0x3BDE006A),  # _drawThemeTab: addi r30,r30,138 -> 106
    0x93996CB0: (0x3BC0008A, 0x3BC0006A),  # _drawThemeTab: li r30,138 -> 106
    0x9395476C: (0x38000000, 0x38000005),  # _tabHeight: _maxOverlap = 5
    0x93954774: (0x38400007, 0x3840000C),  # _tabHeight: _endTabWidth (bottom) = 12
    0x93954784: (0x69200001, 0x2C090001),  # cmpwi r9,1 (replaces xori r0,r9,1)
    0x93954788: (0x7C0000D0, 0x3882000A),  # li r2,10 (replaces neg r0,r0)
    0x9395478C: (0x54020FFE, 0x41820008),  # beq +8 (replaces srwi r2,r0,31)
    0x93954790: (0x38420008, 0x3882000C),  # li r2,12 (replaces addi r2,r2,8)
    0x939547A0: (0x3800000F, 0x38000019),  # _tabHeight (bottom) = 25
    0x939547AC: (0x38000014, 0x38000013),  # _tabHeight (EW) = 19
    0x939547B4: (0x38000018, 0x38000019),  # _tabHeight (top) = 25
}

# _drawThemeTab tab-image fetches (fill, caps, caps2) and their wrappers.
SITE_TAB_FILL = 0x93996BC0
SITE_TAB_CAPS = 0x93996C04
SITE_TAB_CAPS2 = 0x93996CF8
TAB_FILL_WRAPPER = 0x93996D58
TAB_CAPS_WRAPPER = 0x93996D7C

SITE_PULSE_CAPS = 0x93823C70  # bl wrapper A (theme-image caps fetch)
SITE_PULSE_FILL = 0x93823C84  # bl wrapper B (theme-image fill fetch)
WRAPPER_A = 0x93823F00
WRAPPER_B = 0x93823F20

# Fitted against Puma's button-title shadow fringe (see PORTING-LOG).
SHADOW_DX = 0.0
SHADOW_DY = -2.0
SHADOW_BLUR = 2.0
SHADOW_ALPHA = 0.37

# Cave stack frame (size 0xC0):
#   0x60..0x80  saved caller args r3..r11 (self is the saved r4 at 0x64)
#   0x84        saved r12 (IMP address / PIC base for the body)
#   0x88        NSGraphicsContext object, 0x8C CGContextRef
#   0x90        CGColorSpaceRef,        0x94 CGColorRef
#   0x98        saved body result
#   0xA0..0xAC  RGBA components passed to CGColorCreate
FRAME = 0xC0
ARGS_OFF = 0x60
SELF_OFF = ARGS_OFF + 4  # saved r4
R12_OFF = 0x84
CTXOBJ_OFF = 0x88
CTX_OFF = 0x8C
CS_OFF = 0x90
COLOR_OFF = 0x94
RESULT_OFF = 0x98
RGBA_OFF = 0xA0


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def mflr(rd: int) -> int:
    return 0x7C0802A6 | (rd << 21)


def stw(rs: int, d: int, ra: int) -> int:
    return (36 << 26) | (rs << 21) | (ra << 16) | (d & 0xFFFF)


def stwu(rs: int, d: int, ra: int) -> int:
    return (37 << 26) | (rs << 21) | (ra << 16) | (d & 0xFFFF)


def lwz(rd: int, d: int, ra: int) -> int:
    return (32 << 26) | (rd << 21) | (ra << 16) | (d & 0xFFFF)


def addi(rd: int, ra: int, si: int) -> int:
    return (14 << 26) | (rd << 21) | (ra << 16) | (si & 0xFFFF)


def addis(rd: int, ra: int, si: int) -> int:
    return (15 << 26) | (rd << 21) | (ra << 16) | (si & 0xFFFF)


def cmpwi(ra: int, si: int) -> int:
    return (11 << 26) | (ra << 16) | (si & 0xFFFF)


def bl_word(cur: int, target: int) -> int:
    return (18 << 26) | ((((target - cur) >> 2) & 0xFFFFFF) << 2) | 1


def b_word(cur: int, target: int) -> int:
    return (18 << 26) | (((target - cur) >> 2) & 0xFFFFFF) << 2


def blr_word() -> int:
    return 0x4E800020


class Asm:
    def __init__(self, base: int):
        self.base = base
        self.words: list[int] = []
        self.labels: dict[str, int] = {}
        self.fixups: list[tuple[int, str, object]] = []

    @property
    def cur(self) -> int:
        return self.base + 4 * len(self.words)

    def label(self, name: str) -> None:
        self.labels[name] = self.cur

    def emit(self, word: int) -> None:
        self.words.append(word & 0xFFFFFFFF)

    def load_abs(self, rd: int, target_va: int) -> None:
        """Load runtime address of target_va into rd (works under dyld slide)."""
        cur = self.cur
        self.emit(bl_word(cur, cur + 4))
        self.emit(mflr(rd))
        delta = target_va - (cur + 4)
        hi = ((delta + 0x8000) >> 16) & 0xFFFF
        lo = delta & 0xFFFF
        self.emit(addis(rd, rd, hi))
        self.emit(addi(rd, rd, lo))

    def load_cell(self, rd: int, cell_va: int) -> None:
        """rd = *runtime(cell_va)."""
        self.load_abs(rd, cell_va)
        self.emit(lwz(rd, 0, rd))

    def branch(self, kind: str, target: str) -> None:
        self.fixups.append((len(self.words), kind, target))
        self.emit(0)

    def bne(self, label: str) -> None:
        self.fixups.append((len(self.words), "bne", label))
        self.emit(0)

    def beq(self, label: str) -> None:
        self.fixups.append((len(self.words), "beq", label))
        self.emit(0)

    def bge(self, label: str) -> None:
        self.fixups.append((len(self.words), "bge", label))
        self.emit(0)

    def b(self, label: str) -> None:
        self.branch("b", label)

    def bl(self, target: object) -> None:
        self.fixups.append((len(self.words), "bl", target))
        self.emit(0)

    def finish(self, literals: bytes) -> bytes:
        for idx, kind, target in self.fixups:
            cur = self.base + 4 * idx
            tgt = self.labels[target] if isinstance(target, str) else int(target)
            if kind == "bl":
                word = bl_word(cur, tgt)
            elif kind == "b":
                word = b_word(cur, tgt)
            elif kind == "bne":
                # bc BO=4 (branch if cond false), BI=2 (eq): bne.
                disp = (tgt - cur) >> 2
                word = 0x40820000 | ((disp & 0x3FFF) << 2)
            elif kind == "beq":
                # bc BO=12 (branch if cond true), BI=2 (eq): beq.
                disp = (tgt - cur) >> 2
                word = 0x41820000 | ((disp & 0x3FFF) << 2)
            elif kind == "bge":
                # bc BO=4 (branch if cond false), BI=0 (lt): bge.
                disp = (tgt - cur) >> 2
                word = 0x40800000 | ((disp & 0x3FFF) << 2)
            else:
                raise ValueError(kind)
            self.words[idx] = word
        return b"".join(struct.pack(">I", w) for w in self.words) + literals


def build_cave() -> bytes:
    a = Asm(CAVE_VMADDR)
    lit_base = CAVE_VMADDR + 0x340

    def load_lit(reg: int, index: int, floating: bool = False) -> None:
        a.load_abs(11, lit_base + index * 4)
        if floating:
            a.emit(0xC0000000 | (reg << 21) | (11 << 16) | 0)  # lfs reg,0(r11)
        else:
            a.emit(lwz(reg, 0, 11))

    def call_body() -> None:
        # The method entry word is replaced by the branch to this cave, so
        # call the body at +4 (past its `mflr r0`).  The body stores the
        # r0 register (normally the LR it just captured) as its return
        # address and restores it on exit, so r0 must hold the address of
        # the instruction after the `bl` to the body.  Compute it via r11
        # (`addi r0,r0,12` would assemble as `li r0,12` because an RA
        # field of 0 means literal zero), then reload the saved r11:
        #   bl +4 / mflr r11 / addi r0,r11,16 / lwz r11,saved / bl BODY
        a.emit(bl_word(a.cur, a.cur + 4))
        a.emit(mflr(11))
        a.emit(addi(0, 11, 16))
        a.emit(lwz(11, ARGS_OFF + 8 * 4, 1))  # restore saved r11
        a.bl(DRAW_TITLE_BODY)

    def restore_args() -> None:
        for i, reg in enumerate(range(3, 12)):
            a.emit(lwz(reg, ARGS_OFF + 4 * i, 1))
        a.emit(lwz(12, R12_OFF, 1))  # r12 = IMP address (body's PIC base)

    a.label("entry")
    a.emit(mflr(0))
    a.emit(stw(0, 8, 1))
    a.emit(stwu(1, -FRAME, 1))
    for i, reg in enumerate(range(3, 12)):
        a.emit(stw(reg, ARGS_OFF + 4 * i, 1))
    a.emit(stw(12, R12_OFF, 1))
    # if ([self _hasImage]) goto no_shadow   (self is saved r4: stret ABI)
    a.emit(lwz(3, SELF_OFF, 1))
    a.load_cell(4, SEL_HAS_IMAGE)
    a.bl(STUB_MSGSEND)
    a.emit(cmpwi(3, 0))
    a.bne("no_shadow")
    # if ([self bezelStyle] == 0) goto no_shadow.  Puma's _setTextShadow
    # is reached from drawInteriorWithFrame:inView: only on the bezeled
    # title paths; bezelStyle 0 (the default) draws through the NSCell
    # path in Puma/Jaguar and has no text shadow there either (verified
    # per-style against Puma/Jaguar test buttons, see PORTING-LOG).
    a.emit(lwz(3, SELF_OFF, 1))
    a.load_cell(4, SEL_BEZEL_STYLE)
    a.bl(STUB_MSGSEND)
    a.emit(cmpwi(3, 0))
    a.beq("no_shadow")
    # ctx = [[NSGraphicsContext currentContext] graphicsPort]
    a.load_cell(3, CLS_GRAPHICS_CONTEXT)
    a.load_cell(4, SEL_CURRENT_CONTEXT)
    a.bl(STUB_MSGSEND)
    a.emit(stw(3, CTXOBJ_OFF, 1))
    a.load_cell(4, SEL_GRAPHICS_PORT)
    a.bl(STUB_MSGSEND)
    a.emit(stw(3, CTX_OFF, 1))  # CGContextRef
    # CGContextSaveGState(ctx)
    a.emit(lwz(3, CTX_OFF, 1))
    a.bl(STUB_SAVE_GSTATE)
    # cs = CGColorSpaceCreateDeviceRGB()
    a.bl(STUB_CS_CREATE)
    a.emit(stw(3, CS_OFF, 1))
    # rgba {0,0,0,alpha} at RGBA_OFF(r1)
    a.emit(addi(3, 0, 0))
    a.emit(stw(3, RGBA_OFF, 1))
    a.emit(stw(3, RGBA_OFF + 4, 1))
    a.emit(stw(3, RGBA_OFF + 8, 1))
    load_lit(1, 3, floating=True)  # alpha
    a.emit(0xD0210000 | (1 << 21) | (1 << 16) | (RGBA_OFF + 12))  # stfs f1,...
    # color = CGColorCreate(cs, rgba)
    a.emit(lwz(3, CS_OFF, 1))
    a.emit(addi(4, 1, RGBA_OFF))
    a.bl(STUB_COLOR_CREATE)
    a.emit(stw(3, COLOR_OFF, 1))
    # CGColorSpaceRelease(cs)
    a.emit(lwz(3, CS_OFF, 1))
    a.bl(STUB_CS_RELEASE)
    # CGContextSetShadowWithColor(ctx, {dx,dy}, blur, color)
    a.emit(lwz(3, CTX_OFF, 1))
    load_lit(4, 0)  # dx bits
    load_lit(5, 1)  # dy bits
    load_lit(1, 2, floating=True)  # blur
    a.emit(lwz(7, COLOR_OFF, 1))
    a.bl(STUB_SET_SHADOW_COLOR)
    # restore caller args and call original body
    restore_args()
    call_body()
    a.emit(stw(3, RESULT_OFF, 1))  # result (unused, kept like Jaguar cave)
    # CGContextRestoreGState(ctx); CGColorRelease(color)
    a.emit(lwz(3, CTX_OFF, 1))
    a.bl(STUB_RESTORE_GSTATE)
    a.emit(lwz(3, COLOR_OFF, 1))
    a.bl(STUB_COLOR_RELEASE)
    a.emit(lwz(3, RESULT_OFF, 1))
    a.b("done")
    a.label("no_shadow")
    restore_args()
    call_body()
    a.label("done")
    a.emit(lwz(0, FRAME + 8, 1))
    a.emit(addi(1, 1, FRAME))
    a.emit(0x7C0803A6)  # mtlr r0
    a.emit(blr_word())
    # Cave C: pulse-path second-pair caps fetch (wrapper A).  Force the
    # dark part 1 unless this is the inactive/gray variation (7), where
    # the computed part (0 for a paused default button) must be kept.
    a.label("caveC")
    a.emit(cmpwi(6, 7))
    a.beq("caveC_done")
    a.emit(addi(4, 0, 1))
    a.label("caveC_done")
    a.branch("b", WRAPPER_A)
    # Cave D: pulse-path second-pair fill fetch (wrapper B); the tint
    # variation arrives in r5 here.
    a.label("caveD")
    a.emit(cmpwi(5, 7))
    a.beq("caveD_done")
    a.emit(addi(4, 0, 1))
    a.label("caveD_done")
    a.branch("b", WRAPPER_B)
    # Cave E: _drawThemeTab fill fetch.  Jaguar passes subfield 0x200 in
    # r5 and variation (1=foreground, 0=secondary) in r6.
    a.label("caveE")
    a.emit(addi(5, 0, 0x200))
    a.emit(cmpwi(3, 107))
    a.beq("caveE_sec")
    a.emit(addi(6, 0, 1))
    a.b("caveE_done")
    a.label("caveE_sec")
    a.emit(addi(6, 0, 0))
    a.label("caveE_done")
    a.branch("b", TAB_FILL_WRAPPER)
    # Cave F: _drawThemeTab caps fetch.  Jaguar passes subfield 0x200 in
    # r6 and variation in r7.
    a.label("caveF")
    a.emit(addi(6, 0, 0x200))
    a.emit(cmpwi(3, 107))
    a.beq("caveF_sec")
    a.emit(addi(7, 0, 1))
    a.b("caveF_done")
    a.label("caveF_sec")
    a.emit(addi(7, 0, 0))
    a.label("caveF_done")
    a.branch("b", TAB_CAPS_WRAPPER)
    # Cave G: _drawThemeTab third fetch.  Tiger's segmented style fetches
    # a separate right-end/separator image (subfields 0x1000/0x6000);
    # Jaguar draws the same caps image at both ends, so fetch caps again.
    a.label("caveG")
    a.emit(addi(5, 0, 0))
    a.emit(addi(6, 0, 0x200))
    a.emit(cmpwi(3, 107))
    a.beq("caveG_sec")
    a.emit(addi(7, 0, 1))
    a.b("caveG_done")
    a.label("caveG_sec")
    a.emit(addi(7, 0, 0))
    a.label("caveG_done")
    a.branch("b", TAB_CAPS_WRAPPER)
    literals = b"".join(
        struct.pack(">f", v) for v in (SHADOW_DX, SHADOW_DY, SHADOW_BLUR, SHADOW_ALPHA, 0.0)
    )
    a.finish(b"")  # apply branch fixups to a.words
    code_end = CAVE_VMADDR + len(a.words) * 4
    assert code_end <= lit_base, (hex(code_end), hex(lit_base))
    pad = lit_base - code_end
    raw = b"".join(struct.pack(">I", w) for w in a.words)
    code = raw + b"\0" * pad + literals
    assert CAVE_VMADDR + len(code) <= TEXT_VMADDR + TEXT_SECTION_FO
    return code, a.labels


def patch(data: bytes) -> bytes:
    got = md5_bytes(data)
    if got not in OUTPUT_BY_INPUT:
        raise SystemExit(
            f"Unexpected Tiger 10.4.11 AppKit MD5 {got} "
            f"(expected one of {list(OUTPUT_BY_INPUT)})"
        )
    expected_final = OUTPUT_BY_INPUT[got]
    code, cave_labels = build_cave()
    out = bytearray(data)
    if out[CAVE_FO : CAVE_FO + len(code)] != b"\0" * len(code):
        raise SystemExit("AppKit header padding cave is not empty")
    if out[DRAW_TITLE - TEXT_VMADDR : DRAW_TITLE - TEXT_VMADDR + 4] != struct.pack(">I", 0x7C0802A6):
        raise SystemExit("Unexpected bytes at drawTitle entry (want mflr r0)")
    out[CAVE_FO : CAVE_FO + len(code)] = code
    fo = DRAW_TITLE - TEXT_VMADDR
    # Plain `b`, not `bl`: LR must keep the caller's return address so the
    # cave can return straight there after calling the body at +4.
    out[fo : fo + 4] = struct.pack(">I", b_word(DRAW_TITLE, CAVE_VMADDR))

    # Force NSWindow/NSSurface windows alpha-capable, but leave
    # -[NSWindow setOpaque:] unpatched (see note at OPACITY_LI_R5_SITES).
    for va, expected in OPACITY_LI_R5_SITES.items():
        fo = va - TEXT_VMADDR
        got = struct.unpack_from(">I", out, fo)[0]
        if got != expected:
            raise SystemExit(f"Unexpected bytes at AppKit {va:#x}: {got:#x}")
        struct.pack_into(">I", out, fo, LI_R5_ZERO)
    for va, wrapper, cave_label in (
        (SITE_PULSE_CAPS, WRAPPER_A, "caveC"),
        (SITE_PULSE_FILL, WRAPPER_B, "caveD"),
    ):
        fo = va - TEXT_VMADDR
        got = struct.unpack_from(">I", out, fo)[0]
        if got != bl_word(va, wrapper):
            raise SystemExit(f"Unexpected bytes at AppKit {va:#x}: {got:#x}")
        struct.pack_into(">I", out, fo, bl_word(va, cave_labels[cave_label]))
    for va, wrapper, cave_label in (
        (SITE_TAB_FILL, TAB_FILL_WRAPPER, "caveE"),
        (SITE_TAB_CAPS, TAB_CAPS_WRAPPER, "caveF"),
        (SITE_TAB_CAPS2, TAB_CAPS_WRAPPER, "caveG"),
    ):
        fo = va - TEXT_VMADDR
        got = struct.unpack_from(">I", out, fo)[0]
        if got != bl_word(va, wrapper):
            raise SystemExit(f"Unexpected bytes at AppKit {va:#x}: {got:#x}")
        struct.pack_into(">I", out, fo, bl_word(va, cave_labels[cave_label]))
    for va, (expected, new_word) in TAB_WORD_SITES.items():
        fo = va - TEXT_VMADDR
        got = struct.unpack_from(">I", out, fo)[0]
        if got != expected:
            raise SystemExit(f"Unexpected bytes at AppKit {va:#x}: {got:#x}")
        struct.pack_into(">I", out, fo, new_word)
    fo = IS_OPAQUE_ENTRY - TEXT_VMADDR
    got = struct.unpack_from(">II", out, fo)
    if got != IS_OPAQUE_WORDS:
        raise SystemExit(f"Unexpected bytes at AppKit isOpaque: {got!r}")
    struct.pack_into(">II", out, fo, LI_R3_ZERO, BLR_WORD)
    patched = bytes(out)
    got = md5_bytes(patched)
    if got != expected_final:
        raise SystemExit(f"Patched AppKit MD5 {got} (expected {expected_final})")
    return patched


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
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
