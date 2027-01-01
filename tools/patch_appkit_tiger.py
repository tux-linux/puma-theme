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
third fetch reuses the caps image, as Jaguar does).  It also zeroes
_tabRectForTabViewItem's +/-4 adjustments for top tabs and subtracts
the stored 5px rect-y offset (4px for the selected tab, whose Jaguar
rect sits 1px lower; Tiger's _doLayoutTabs stores _maxOverlap in
rect.y, Jaguar stores 0) via a wrapper cave, so draw rects match
Jaguar's.  _labelRectForTabRect:forItem: loads the adjacent 4.0
literal instead of 2.0 so top-tab labels sit 2px higher, at Puma's
rows.  Finally, _drawBorder:inRect: for top tabs is redirected through
a cave that draws the Puma/Jaguar border from the theme art: kind-109
pane fill (8x8 tile) tiled window-aligned and clipped to fillRect,
kind-109 21px corner pieces plus stretched side/top/bottom shadow
strips, and the kind-108 Tab Pane Bar (1px left/right caps plus an
8px tiled 8x10 fill covering bar.x+1..bar.x+w-2) -- instead of
Tiger's rounded-rect box.  _drawThemeTab:withState:inRect: for top
tabs (caveJ) draws kind 106/107 tabs from the theme art: half-clipped
caps (capW/2 left at rect.x, right at rect.x+w-capW/2, full image
height, top at rect.y-var so both kinds share Puma's top) and an 8px
tiled fill (8x27/8x25, full height incl. alpha rows) between them;
labels are left to NSTabView's own _drawOrientedLabel: draw.  All
image slices go through a shared drawslice routine (NSImage
drawInRect:fromRect: with CTM flip) and a shared tileslice loop.
Inactive windows use Puma's inactive tab art: selected foreground tabs
and the tab bar fetch theme variation 7 (inactive), with the inactive
selected fill fetched from theme part 3 (pxm#2399); unselected tabs
stay variation 0.  The key/app-active state is read directly from the
NSView window ivar (+0x30), NSWindow flags (+0x70 bit 0x08000000) and
NSApp+0x34 bit 0x20000000.  NSTabView -_windowChangedKeyState is
patched to call setNeedsDisplay:YES instead of redrawing only
_themeTabAndBarArea, so the bar and tabs both repaint when the window
gains/loses key status.  Pressed tabs (NSTabViewItem tab state 2) use the
Puma pressed art: kind 107 with theme part 2 (darker grey), while the
selected/unselected geometry still comes from state 0/1; a held or
dragged tab header matches Puma.  _setNeedsDisplayForTabViewItem:'s
tab-rect call gets its selectable-tab rect height expanded by 2px
(kind 106 selected art is 27px tall vs the 25px rect) so tab switches
also invalidate and repaint the bottom two rows of the old/new selected
tabs (no stale band after switching).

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
    "fc21c17e608a4e81d9fc995e9340b76e": "1ef1c8bdce512eb502fe02f250305c5e",
    "3a0b176dd3e8cea67364f9b3248088d0": "213599672ee898320f9e176d67fa20ac",
}

TEXT_VMADDR = 0x93789000
CAVE_VMADDR = 0x9378a26c  # header padding zero run (file offset 0x126c)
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
STUB_MSGSEND_STRET = 0x93CC8FE0  # _objc_msgSend_stret
STUB_SAVE_GSTATE = 0x93CCABC0  # _CGContextSaveGState
STUB_RESTORE_GSTATE = 0x93CCAD20  # _CGContextRestoreGState
STUB_SET_SHADOW_COLOR = 0x93CCE8A0  # _CGContextSetShadowWithColor
STUB_CS_CREATE = 0x93CCAE40  # _CGColorSpaceCreateDeviceRGB
STUB_COLOR_CREATE = 0x93CCAAA0  # _CGColorCreate (note: not 0x93CCCAA0 = NewSpeechChannel)
STUB_COLOR_RELEASE = 0x93CCA6C0  # _CGColorRelease
STUB_CS_RELEASE = 0x93CCA0C0  # _CGColorSpaceRelease
STUB_CG_DRAW_IMAGE = 0x93CCA820  # _CGContextDrawImage
STUB_TRANSLATE_CTM = 0x93CCBB20  # _CGContextTranslateCTM
STUB_SCALE_CTM = 0x93CCBAE0  # _CGContextScaleCTM
STUB_CLIP_RECT = 0x93CCAC00  # _CGContextClipToRect
STUB_SET_PATTERN_PHASE = 0x93CCBAC0  # _CGContextSetPatternPhase
STUB_RESTORE_GSTATE = 0x93CCAD20  # _CGContextRestoreGState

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
TAB_RECT_ENTRY = 0x93996820  # -[NSTabView _tabRectForTabViewItem:]
TAB_RECT_FIVE = 0x93DBC3C0     # double 5.0 literal in __literal8
TAB_RECT_FOUR = 0x93DBC348     # double 4.0 literal in __literal8
SEL_SELECTEDTAB_CELL = 0xA37C91FC  # selectedTabViewItem selector cell

# Pane border cave (_drawBorder:inRect: top-tab path).
DRAW_BORDER = 0x93954800       # -[NSTabView _drawBorder:inRect:]
SEL_TABBAR_CELL = 0xA37FC81C   # _getThemeImageTabBarRect:backgroundRect:fillBackgroundRect:
SEL_CONTROLCOLOR_CELL = 0xA37C2D00
SEL_PATTERN_CELL = 0xA37C3F00    # colorWithPatternImage:
SEL_CONVERT_CELL = 0xA37C2A8C    # convertPoint:toView:
SEL_WINDOW_CELL = 0xA37C2830     # window
SEL_SET_CELL = 0xA37C2C9C        # set
SEL_TITLERECT_CELL = 0xA37C926C  # _titleRectForTabViewItem:
SEL_PATTERNIMAGE_CELL = 0xA37C3EF8  # patternImage
TAB_DRAW_ENTRY = 0x93996A00      # -[NSTabView _drawThemeTab:withState:inRect:]
SEL_CONTENTVIEW_CELL = 0xA37C2DB0     # contentView
SEL_BOUNDS_CELL = 0xA37C2CB8     # bounds
DOUBLE_2_52 = 0x93DBC300         # 4503601774854144.0 literal in __literal8
SEL_BLACKCOLOR_CELL = 0xA37C2D80
SEL_FONT_CELL = 0xA37C3048       # font
SEL_LABEL_CELL = 0xA37C7830      # label
SEL_DRAWATTR_CELL = 0xA37C4648   # drawInRect:withAttributes:
SEL_DRAWATPOINT_CELL = 0xA37CA9C4  # drawAtPoint:withAttributes:
SEL_DICTWOAK_CELL = 0xA37C2FBC   # dictionaryWithObjectsAndKeys:
CLS_NSDICT_CELL = 0xA37CD834     # NSDictionary class ref
NSFONTATTR_VAR = 0xA378AB48      # _NSFontAttributeName variable
SEL_SET_CELL = 0xA37C2C9C
SEL_DRAWINRECT_CELL = 0xA37C369C  # drawInRect:fromRect:operation:fraction:
SEL_BACKGROUNDCOLOR_CELL = 0xA37C2D48
CLS_NSCOLOR_CELL = 0xA37CD7F0
FILL_RECT_HELPER = 0x937D9514  # internal _NSRectFill (rect words in r3-r6)
FRAME_RECT_HELPER = 0x938AE074  # internal _NSFrameRect (rect words in r3-r6)

# NSTabView -_windowChangedKeyState invalidates only _themeTabAndBarArea
# (Tiger's tab strip excludes the Puma-style bar): redirect its final
# setNeedsDisplayInRect: call to setNeedsDisplay:YES so the whole tab view
# (caveI bar + caveJ tabs) redraws when the window key state changes.
KEY_REDRAW_SEL_SITE = 0x938A6E90
KEY_REDRAW_SEL_OLD = 0x8084D0A8  # lwz r4,-0x2f58(r4) = setNeedsDisplayInRect:
KEY_REDRAW_SEL_NEW_DISP = -0x3F38  # cell 0xA37C2EC4 = setNeedsDisplay:
KEY_REDRAW_ARG_SITE = 0x938A6E98
KEY_REDRAW_ARG_OLD = 0x7CBD84AA  # lswi r5,r29,0x10 (rect arg)
KEY_REDRAW_ARG_NEW = 0x38A00001  # li r5,1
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
    # _tabRectForTabViewItem field-0 adjustment constant 4.0 -> 0.0
    # (load from the 0.0 literal at 0x93DBCAD4 instead of 4.0 at
    # 0x93DBCAF8; Jaguar applies no x/y/w/h adjustments for top tabs).
    0x939968B8: (0xC00262D8, 0xC00262B4),
    0x93996904: (0xC00262D8, 0xC00262B4),
    0x93996978: (0xC00262D8, 0xC00262B4),
    0x939969BC: (0xC00262D8, 0xC00262B4),
    # _labelRectForTabRect:forItem: top-tab titleRect.y offset const
    # 2.0 -> 4.0 (load the adjacent 4.0 literal): Tiger title rects sit
    # 2px low vs Puma/Jaguar (y=9 vs 7 for font 11), shifting every
    # top-tab label down 2px.  Both paths (selected/aligned variants)
    # load the orientation-0 double at PIC+0x63A0.
    0x939960AC: (0xC80263A0, 0xC8026398),  # lfd f0, 2.0 -> 4.0 (top)
    0x9399612C: (0xC80263A0, 0xC8026398),  # lfd f0, 2.0 -> 4.0 (top, path B)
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


def lfs_word(fd: int, ra: int, disp: int) -> int:
    return (48 << 26) | (fd << 21) | (ra << 16) | (disp & 0xFFFF)


def stfs_word(fs: int, ra: int, disp: int) -> int:
    return (52 << 26) | (fs << 21) | (ra << 16) | (disp & 0xFFFF)


def fadds_word(fd: int, fa: int, fb: int) -> int:
    return 0xEC000000 | (fd << 21) | (fa << 16) | (fb << 11) | 42


def fsubs_word(fd: int, fa: int, fb: int) -> int:
    return 0xEC000000 | (fd << 21) | (fa << 16) | (fb << 11) | 40


def lfd_word(fd: int, ra: int, disp: int) -> int:
    return (50 << 26) | (fd << 21) | (ra << 16) | (disp & 0xFFFF)


def stfd_word(fs: int, ra: int, disp: int) -> int:
    return (54 << 26) | (fs << 21) | (ra << 16) | (disp & 0xFFFF)


def fctiwz_word(fd: int, fa: int) -> int:
    return 0xFC00001E | (fd << 21) | (fa << 16)


def divwi_word(rs: int, imm: int) -> int:
    return (11 << 26) | (rs << 21) | (rs << 16) | (imm & 0xFFFF)


def mullw_word(rd: int, ra: int, rb: int) -> int:
    return (31 << 26) | (rd << 21) | (ra << 16) | (rb << 11) | 470


def subf_word(rd: int, ra: int, rb: int) -> int:
    return (31 << 26) | (rd << 21) | (ra << 16) | (rb << 11) | 80


def add_word(rd: int, ra: int, rb: int) -> int:
    return (31 << 26) | (rd << 21) | (ra << 16) | (rb << 11) | (266 << 1)


def slwi_word(rd: int, ra: int, n: int) -> int:
    # rlwinm rd, ra, n, 0, 31-n  (rd = ra << n)
    return (21 << 26) | (rd << 21) | (ra << 16) | (n << 11) | ((31 - n) << 1)


def srwi_word(rd: int, ra: int, n: int) -> int:
    # rlwinm rd, ra, 32-n, n, 31  (rd = ra >> n)
    return (21 << 26) | (rd << 21) | (ra << 16) | ((32 - n) << 11) | (n << 6) | (31 << 1)


def lis_word(rd: int, imm16: int) -> int:
    return (15 << 26) | (rd << 21) | (imm16 & 0xFFFF)


def mr(ra: int, rs: int) -> int:
    return (31 << 26) | (rs << 21) | (ra << 16) | (rs << 11) | (444 << 1)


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

    def load_cell_r12(self, rd: int, cell_va: int, anchor: int = 0x93996A00) -> None:
        """rd = *runtime(cell_va) via r12 (PIC base = anchor). 2 insns."""
        delta = cell_va - anchor
        hi = (delta + 0x8000) >> 16
        lo = delta - (hi << 16)
        self.emit(addis(rd, 12, hi))
        self.emit(lwz(rd, lo, rd))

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

    def blt(self, label: str) -> None:
        self.fixups.append((len(self.words), "blt", label))
        self.emit(0)

    def bun(self, label: str) -> None:
        self.fixups.append((len(self.words), "bun", label))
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
            elif kind == "blt":
                # bc BO=12 (branch if cond true), BI=0 (lt): blt.
                disp = (tgt - cur) >> 2
                word = 0x41800000 | ((disp & 0x3FFF) << 2)
            elif kind == "bun":
                # bc BO=12, BI=3 (SO/unordered after fcmpu): bun.
                disp = (tgt - cur) >> 2
                word = 0x41830000 | ((disp & 0x3FFF) << 2)
            else:
                raise ValueError(kind)
            self.words[idx] = word
        return b"".join(struct.pack(">I", w) for w in self.words) + literals


def build_cave() -> bytes:
    a = Asm(CAVE_VMADDR)
    lit_base = 0x9378aeb0  # __text start (end of header padding)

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
        a.bl("restore_args_sub")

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
    _ab = struct.unpack(">I", struct.pack(">f", SHADOW_ALPHA))[0]
    a.emit(lis_word(3, (_ab >> 16) & 0xFFFF))
    a.emit((24 << 26) | (3 << 21) | (3 << 16) | (_ab & 0xFFFF))  # ori r3,r3,lo
    a.emit(stw(3, RGBA_OFF + 12, 1))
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
    a.emit(addi(4, 0, 0))  # dx = 0.0 bits
    a.emit(lis_word(5, 0xC000))  # dy = -2.0 bits
    a.emit(lis_word(11, 0x4000))  # blur = 2.0 via CS_OFF scratch (cs released)
    a.emit(stw(11, CS_OFF, 1))
    a.emit(lfs_word(1, 1, CS_OFF))
    a.emit(lwz(7, COLOR_OFF, 1))
    a.bl(STUB_SET_SHADOW_COLOR)
    # restore caller args and call original body
    restore_args()
    call_body()
    # CGContextRestoreGState(ctx); CGColorRelease(color)
    a.emit(lwz(3, CTX_OFF, 1))
    a.bl(STUB_RESTORE_GSTATE)
    a.emit(lwz(3, COLOR_OFF, 1))
    a.bl(STUB_COLOR_RELEASE)
    a.b("done")
    a.label("no_shadow")
    restore_args()
    call_body()
    a.label("done")
    a.emit(lwz(0, FRAME + 8, 1))
    a.emit(addi(1, 1, FRAME))
    a.emit(0x7C0803A6)  # mtlr r0
    a.emit(blr_word())
    a.label("restore_args_sub")
    for i, reg in enumerate(range(3, 12)):
        a.emit(lwz(reg, ARGS_OFF + 4 * i, 1))
    a.emit(lwz(12, R12_OFF, 1))  # r12 = IMP address (body's PIC base)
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
    # Cave F/G: _drawThemeTab caps fetches (shared variation tail).
    # Jaguar passes subfield 0x200 in r6 and variation in r7; G's
    # segmented separator fetch becomes a second caps fetch (same
    # image at both ends, like Jaguar).
    a.label("caveF")
    a.emit(addi(6, 0, 0x200))
    a.b("caveFG_var")
    a.label("caveG")
    a.emit(addi(5, 0, 0))
    a.emit(addi(6, 0, 0x200))
    a.label("caveFG_var")
    a.emit(cmpwi(3, 107))
    a.beq("caveFG_sec")
    a.emit(addi(7, 0, 1))
    a.b("caveFG_tail")
    a.label("caveFG_sec")
    a.emit(addi(7, 0, 0))
    a.label("caveFG_tail")
    a.branch("b", TAB_CAPS_WRAPPER)
    # Cave H: _tabRectForTabViewItem wrapper.  Call the original, then
    # for top tabs (tabViewType ivar at +0x5c == 0) subtract the stored
    # 5px rect-y offset (_maxOverlap that Tiger's _doLayoutTabs writes
    # into rect.y; Jaguar stores 0).  Entered via plain `b` from the
    # method entry (LR = caller's return, stret ABI: r3=retbuf,
    # r4=self, r5=sel, r6=item).
    a.label("caveH")
    a.emit(mflr(0))
    a.emit(stw(0, 8, 1))
    a.emit(stwu(1, -0x60, 1))
    a.emit(stw(4, 0x44, 1))  # self
    a.emit(stw(6, 0x4C, 1))  # item
    a.emit(stw(12, 0x50, 1))  # PIC anchor (r12 is volatile across body call)
    # Call the body at entry+4 (the entry word is now the branch here);
    # preset r0 to the return address, as the body saves r0 as its LR.
    # r12 is the method's PIC anchor, so the continuation address is a
    # fixed offset from it (no bl/mflr dance needed).
    cont = a.cur + 12
    delta = cont - 0x93996820
    hi = (delta + 0x8000) >> 16
    lo = delta - (hi << 16)
    a.emit(addis(11, 12, hi))
    a.emit(addi(0, 11, lo))
    a.bl(TAB_RECT_ENTRY + 4)
    # r3 = return buffer with adjusted rect; self is saved r4 at 0x44(r1).
    a.emit(lwz(11, 0x44, 1))
    a.emit(lwz(11, 0x5C, 11))
    a.emit(cmpwi(11, 0))
    a.bne("caveH_done")
    # Selected tab sits 1px lower in Jaguar than the uniform -5
    # offset gives: subtract 4 for the selected item instead.
    # Item state ivar at +0x1C: 0 = selected, 1 = not (verified by
    # dumping NSTabViewItem memory for selected/unselected items).
    # Load the double literals relative to the saved method anchor
    # (0x50(r1) = 0x93996820); r12 is volatile across the body call.
    d4 = TAB_RECT_FOUR - 0x93996820
    hi4 = (d4 + 0x8000) >> 16
    lo4 = d4 - (hi4 << 16)
    d5 = TAB_RECT_FIVE - 0x93996820
    hi5 = (d5 + 0x8000) >> 16
    lo5 = d5 - (hi5 << 16)
    a.emit(lwz(11, 0x4C, 1))  # item
    a.emit(lwz(11, 0x1C, 11))
    a.emit(cmpwi(11, 0))
    a.bne("caveH_sub5")
    a.emit(lwz(11, 0x50, 1))
    a.emit(addis(11, 11, hi4))
    a.emit(lfd_word(1, 11, lo4))
    a.emit(0xC0030004)  # lfs f0, 4(r3)
    a.emit(0xEC000828)  # fsubs f0, f0, f1
    a.emit(0xD0030004)  # stfs f0, 4(r3)
    a.b("caveH_done")
    a.label("caveH_sub5")
    a.emit(lwz(11, 0x50, 1))
    a.emit(addis(11, 11, hi5))
    a.emit(lfd_word(1, 11, lo5))
    a.emit(0xC0030004)  # lfs f0, 4(r3)
    a.emit(0xEC000828)  # fsubs f0, f0, f1
    a.emit(0xD0030004)  # stfs f0, 4(r3)
    a.label("caveH_done")
    # The selected tab art is 27px tall (kind 106) but Tiger's tab rect
    # is 25px high.  When _setNeedsDisplayForTabViewItem: asks for the
    # rect (return address 0x938a3320), expand its height by 2px so the
    # bottom two rows of selected art are invalidated too.  Other
    # callers (labels, hit testing) keep the stock 25px rect.
    # Compare the saved caller LR (0x68(r1)) with the expected return
    # address using the saved method anchor (0x50(r1)) + delta.
    dlr = 0x938A3320 - 0x93996820
    hilr = (dlr + 0x8000) >> 16
    lolr = dlr - (hilr << 16)
    a.emit(lwz(10, 0x68, 1))
    a.emit(lwz(11, 0x50, 1))
    a.emit(addis(11, 11, hilr))
    a.emit(addi(11, 11, lolr))
    a.emit((31 << 26) | (10 << 16) | (11 << 11))  # cmpw cr0,r10,r11
    a.bne("caveH_noexpand")
    # float 2.0 literal at 0x93dbcaf4, relative to r11 (0x938a3320).
    d2 = 0x93DBCAF4 - 0x938A3320
    hi2 = (d2 + 0x8000) >> 16
    lo2 = d2 - (hi2 << 16)
    a.emit(addis(11, 11, hi2))
    a.emit(lfs_word(1, 11, lo2))
    a.emit(lfs_word(0, 3, 12))
    a.emit(fadds_word(0, 0, 1))
    a.emit(stfs_word(0, 3, 12))
    a.label("caveH_noexpand")
    a.emit(lwz(0, 0x68, 1))
    a.emit(addi(1, 1, 0x60))
    a.emit(0x7C0803A6)  # mtlr r0
    a.emit(blr_word())
    # Cave I: _drawBorder:inRect: wrapper for top tabs.  Jaguar-style
    # pane border (see docstring).  ABI at entry: r3=self, r4=sel,
    # r5=?, rect floats in r6-r9 (x,y,w,h bit patterns on stack copy).
    # Frame 0x140: saved r3-r11 at 0x40-0x60, r12 at 0x64,
    # inRect 0x70, tabBar 0x80, bg 0x90, fill 0xa0, capsImg 0xb0,
    # fillImg 0xb4, destRect 0xb8, srcRect 0xc8, color 0xd8,
    # float consts 0xe0=2.0 0xe4=4.0 0xe8=10.0 0xec=8.0 0xf0=1.0.
    # fetch_kind(r10=kind, r11=subfield) -> r3 = theme image (tail-call)
    a.label("fetch_kind")
    a.emit(mr(3, 10))
    a.emit(addi(4, 0, 0))
    a.emit(mr(5, 11))
    a.emit(addi(6, 0, 0))
    a.emit(addi(7, 0, 1))
    a.emit(cmpwi(10, 108))
    a.bne("fetch_kind_tail")
    a.emit(lwz(7, 0x104, 1))
    a.label("fetch_kind_tail")
    a.branch("b", TAB_CAPS_WRAPPER)
    a.label("caveI")
    a.emit(mflr(0))
    a.emit(stw(0, 8, 1))
    a.emit(stwu(1, -0x140, 1))
    for i, reg in enumerate(range(3, 10)):
        a.emit(stw(reg, 0x40 + 4 * i, 1))
    a.emit(stw(12, 0x64, 1))
    # float constants (bit patterns) into slots 0xe0..0xf0 via r11
    for slot, bits in ((0xE0, 0x40000000),
                       (0xE8, 0x41200000), (0xEC, 0x41000000),
                       (0xF0, 0x3F800000)):
        a.emit(lis_word(11, (bits >> 16) & 0xFFFF))
        a.emit(stw(11, slot, 1))
    a.emit(addi(11, 0, 0))
    a.emit(stw(11, 0xF4, 1))  # 0.0
    a.emit(lis_word(11, 0xBF80))
    a.emit(stw(11, 0xFC, 1))  # -1.0
    # top tabs only?  tabViewType ivar at self+0x5c must be 0.
    a.emit(lwz(11, 0x40, 1))
    a.emit(lwz(11, 0x5C, 11))
    a.emit(cmpwi(11, 0))
    a.bne("caveI_orig")
    # _getThemeImageTabBarRect:&tabBar(0x80) backgroundRect:&bg(0x90)
    # fillBackgroundRect:&fill(0xa0)  (rects returned in flipped coords)
    a.emit(lwz(3, 0x40, 1))
    a.load_cell(4, SEL_TABBAR_CELL)
    a.emit(addi(5, 1, 0x80))
    a.emit(addi(6, 1, 0x90))
    a.emit(addi(7, 1, 0xA0))
    a.bl(STUB_MSGSEND)
    # Rects from _getThemeImageTabBarRect: are already in the flipped
    # drawing coordinates used by the theme helpers (verified: Tiger
    # and Jaguar return identical rects, and Jaguar draws them as-is).
    # pane fill: tile Tab Pane Fill image (kind 109, subfield 0x2000),
    # window-aligned like Jaguar (convertPoint phase).  Rows are
    # uniform across x, so one stretched draw per 8px row band.
    a.emit(addi(10, 0, 109))
    a.emit(addi(11, 0, 0x2000))
    a.bl("fetch_kind")
    a.emit(stw(3, 0xF8, 1))  # paneImg
    # pt = [self convertPoint:{0,0} toView:nil] -> buf 0x110 (x,y)
    a.emit(addi(3, 1, 0x110))
    a.emit(lwz(4, 0x40, 1))
    a.load_cell(5, SEL_CONVERT_CELL)
    a.emit(lwz(6, 0xF4, 1))
    a.emit(lwz(7, 0xF4, 1))
    a.emit(addi(8, 0, 0))
    a.bl(STUB_MSGSEND_STRET)
    # win = [self window]; cv = [win contentView];
    # cr = [cv bounds] -> buf 0x118 (x,y,w,h); cr.h used below.
    a.emit(lwz(3, 0x40, 1))
    a.emit(lwz(3, 0x30, 3))  # [self window] = NSView _window ivar
    # inactive tab-window art: kind-108 bar caps/fill use variation 7
    # when the window is not key (or the app is inactive), else 1.
    # NSWindow flags +0x70 bit 0x08000000 matches -[NSWindow
    # isKeyWindow]; NSApp isActive is bit 0x20000000 of NSApp+0x34.
    # NSApp global address is reached relative to the saved method
    # r12 anchor (0x93954800) for dyld-slide safety.
    a.emit(lwz(11, 0x70, 3))
    a.emit(0x74000000 | (11 << 21) | 0x0800)  # andis. r0,r11,0x800
    a.emit(addi(11, 0, 6))
    a.beq("caveI_key_store")
    a.load_abs(12, 0xA3789078)  # NSApp global (AppKit __DATA)
    a.emit(lwz(12, 0, 12))      # NSApp
    a.emit(lwz(12, 0x34, 12))
    a.emit(0x74000000 | (12 << 21) | 0x2000)  # andis. r0,r12,0x2000
    a.beq("caveI_key_store")
    a.emit(addi(11, 0, 0))
    a.label("caveI_key_store")
    a.emit(addi(11, 11, 1))   # 7 inactive / 1 active
    a.emit(stw(11, 0x104, 1))
    a.load_cell(4, SEL_CONTENTVIEW_CELL)
    a.bl(STUB_MSGSEND)
    a.emit(mr(4, 3))
    a.emit(addi(3, 1, 0x118))
    a.load_cell(5, SEL_BOUNDS_CELL)
    a.bl(STUB_MSGSEND_STRET)
    # flippedOrigin = cr.h - pt.y -> 0x128 (pt.y is the window
    # bottom-left y of the flipped view's top edge)
    a.emit(lfs_word(0, 1, 0x124))
    a.emit(lfs_word(1, 1, 0x114))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0x128))
    # fillTopWin = flippedOrigin + fill.y -> 0x12c
    a.emit(lfs_word(0, 1, 0x128))
    a.emit(lfs_word(1, 1, 0xA4))
    a.emit(fadds_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0x12C))
    # rem = fillTopWin mod 8; anchorY = fill.y - rem + 4 matched the
    # tile's period-4 rows; Puma's pane tile rows sit two rows later,
    # so use +6 instead (+4+2).
    a.emit(lfs_word(0, 1, 0x12C))
    a.emit(fctiwz_word(0, 0))
    a.emit(stfd_word(0, 1, 0x130))
    a.emit(lwz(11, 0x134, 1))  # int(fillTopWin)
    a.emit(mr(9, 11))
    a.emit(0x556BE8FE)  # srwi r11,r11,3
    a.emit(addi(10, 0, 8))
    a.emit(mullw_word(11, 11, 10))
    a.emit(subf_word(11, 11, 9))  # rem = fillTop - 8*(fillTop/8)
    # anchorInt = int(fill.y) - rem
    a.emit(lfs_word(0, 1, 0xA4))
    a.emit(fctiwz_word(0, 0))
    a.emit(stfd_word(0, 1, 0x130))
    a.emit(lwz(10, 0x134, 1))
    a.emit(subf_word(10, 11, 10))
    a.emit(addi(10, 10, 6))
    # float(anchorInt) via 2^52 trick with exact 2^52 double
    a.emit(lis_word(11, 0x4330))
    a.emit(stw(11, 0x130, 1))
    a.emit(stw(10, 0x134, 1))
    a.emit(lfd_word(0, 1, 0x130))
    a.emit(lis_word(11, 0x4330))
    a.emit(stw(11, 0x138, 1))
    a.emit(addi(11, 0, 0))
    a.emit(stw(11, 0x13C, 1))
    a.emit(lfd_word(1, 1, 0x138))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0x120))  # anchorY
    # bottom = fill.y + fill.h -> 0x124
    a.emit(lfs_word(0, 1, 0xA4))
    a.emit(lfs_word(1, 1, 0xAC))
    a.emit(fadds_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0x124))
    # src rect (0,0,8,8) at 0xc8; dest x/w/h static at 0xb8/0xc0/0xc4
    a.emit(lwz(11, 0xF4, 1))
    a.emit(stw(11, 0xC8, 1))
    a.emit(stw(11, 0xCC, 1))
    a.emit(lwz(11, 0xEC, 1))
    a.emit(stw(11, 0xD0, 1))
    a.emit(stw(11, 0xD4, 1))
    a.emit(lwz(11, 0xA0, 1))
    a.emit(stw(11, 0xB8, 1))
    a.emit(lwz(11, 0xA8, 1))
    a.emit(stw(11, 0xC0, 1))
    a.emit(lwz(11, 0xEC, 1))
    a.emit(stw(11, 0xC4, 1))
    # clip tile bands to fillRect (band overshoot above/below fillRect
    # otherwise paints over the tab bottoms and bottom frame strip)
    a.emit(lwz(12, 0x64, 1))
    a.load_cell_r12(3, CLS_GRAPHICS_CONTEXT, anchor=0x93954800)
    a.load_cell_r12(4, SEL_CURRENT_CONTEXT, anchor=0x93954800)
    a.bl(STUB_MSGSEND)
    a.emit(lwz(12, 0x64, 1))
    a.load_cell_r12(4, SEL_GRAPHICS_PORT, anchor=0x93954800)
    a.bl(STUB_MSGSEND)
    a.emit(stw(3, 0x134, 1))
    a.emit(lwz(3, 0x134, 1))
    a.bl(STUB_SAVE_GSTATE)
    a.emit(lwz(3, 0x134, 1))
    a.emit(lwz(4, 0xA0, 1))
    a.emit(lwz(5, 0xA4, 1))
    a.emit(lwz(6, 0xA8, 1))
    a.emit(lwz(7, 0xAC, 1))
    a.bl(STUB_CLIP_RECT)
    a.emit(addi(11, 0, 0))
    a.emit(stw(11, 0x70, 1))  # tile loop counter (0x70 was unused inRect slot)
    a.label("caveI_tileloop")
    # Bands via drawslice (it flips the CTM around the dest centre,
    # i.e. the band centre, matching the old inline flip exactly).
    a.emit(lfs_word(0, 1, 0x120))
    a.emit(stfs_word(0, 1, 0xBC))
    a.emit(lwz(3, 0xF8, 1))
    a.bl("drawslice")
    a.emit(lfs_word(0, 1, 0x120))
    a.emit(lfs_word(1, 1, 0xEC))
    a.emit(fadds_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0x120))
    a.emit(lwz(11, 0x70, 1))
    a.emit(addi(11, 11, 1))
    a.emit(stw(11, 0x70, 1))
    a.emit(cmpwi(11, 1024))
    a.bge("caveI_tileend")  # hard cap: corrupted/NaN rects cannot spin
    a.emit(lfs_word(1, 1, 0x124))
    a.emit(0xFC010000)  # fcmpu cr0, f1, f0 (bottom vs anchor)
    a.bun("caveI_tileend")  # unordered (NaN) -> stop
    a.bge("caveI_tileloop")
    a.label("caveI_tileend")
    a.emit(lwz(3, 0x134, 1))
    a.bl(STUB_RESTORE_GSTATE)
    # Pane frame from kind-109 slices (drawn after the tile fill;
    # tiles are clipped to fillRect so strips composite over the
    # window background like Jaguar):
    # left/right shadow strips from
    # the 42x8 horizontal slice (subfield 0x5000 -> slot 0xB0),
    # top/bottom strips from the 8x38 vertical slice (subfield
    # 0x4000 -> slot 0xB4).  bg rect at 0x90 (x,y,w,h); strips are
    # outside fillRect so drawing order vs the tile fill is free.
    # fromRect y is in image coords (bottom-left origin).
    a.emit(addi(10, 0, 109))
    a.emit(addi(11, 0, 0x5000))
    a.bl("fetch_kind")
    a.emit(stw(3, 0xB0, 1))
    a.emit(addi(10, 0, 109))
    a.emit(addi(11, 0, 0x4000))
    a.bl("fetch_kind")
    a.emit(stw(3, 0xB4, 1))
    # Corner pieces from the 42x38 corner slice (subfield 0 -> 0xD8;
    # tile ctx no longer needed).  Slots still hold top-strip
    # dest/src; corners reuse them (dest y/h and src y/w/h per piece).
    a.emit(addi(10, 0, 109))
    a.emit(addi(11, 0, 0))
    a.bl("fetch_kind")
    a.emit(stw(3, 0xD8, 1))
    # left strip: dest (bg.x, bg.y+7, 10, bg.h-20), src (0,0,10,8)
    a.emit(lfs_word(0, 1, 0x90))
    a.emit(stfs_word(0, 1, 0xB8))
    a.emit(lfs_word(0, 1, 0x94))
    a.emit(lfs_word(1, 1, 0xEC))
    a.emit(fadds_word(0, 0, 1))
    a.emit(lfs_word(1, 1, 0xF0))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0xBC))
    a.emit(lwz(11, 0xE8, 1))
    a.emit(stw(11, 0xC0, 1))
    a.emit(lfs_word(0, 1, 0x9C))
    a.emit(lfs_word(1, 1, 0xE8))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(lfs_word(1, 1, 0xE8))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0xC4))
    a.emit(lwz(11, 0xF4, 1))
    a.emit(stw(11, 0xC8, 1))
    a.emit(stw(11, 0xCC, 1))
    a.emit(lwz(11, 0xE8, 1))
    a.emit(stw(11, 0xD0, 1))
    a.emit(lwz(11, 0xEC, 1))
    a.emit(stw(11, 0xD4, 1))
    a.emit(lwz(3, 0xB0, 1))
    a.bl("drawslice")
    # right strip: dest (bg.x+bg.w-10, bg.y+7, 10, bg.h-20) [y/w/h
    # slots still hold left dest], src (32,0,10,8)
    a.emit(lfs_word(0, 1, 0x90))
    a.emit(lfs_word(1, 1, 0x98))
    a.emit(fadds_word(0, 0, 1))
    a.emit(lfs_word(1, 1, 0xE8))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0xB8))
    a.emit(lis_word(11, 0x4200))  # 32.0
    a.emit(stw(11, 0xC8, 1))
    a.emit(lwz(3, 0xB0, 1))
    a.bl("drawslice")
    # bottom strip: dest (bg.x+21, bg.y+bg.h-13, bg.w-42, 13),
    # src (0,0,8,13) of side slice (image rows 25..37 top-origin).
    # Corners own the outer 21px; 21.0 scratch in dead paneImg slot.
    a.emit(lis_word(11, 0x41A8))
    a.emit(stw(11, 0xF8, 1))
    a.emit(lfs_word(0, 1, 0x90))
    a.emit(lfs_word(1, 1, 0xF8))
    a.emit(fadds_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0xB8))
    a.emit(lfs_word(0, 1, 0x94))
    a.emit(lfs_word(1, 1, 0x9C))
    a.emit(fadds_word(0, 0, 1))
    a.emit(lfs_word(1, 1, 0xE8))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(lfs_word(1, 1, 0xE0))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(lfs_word(1, 1, 0xF0))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0xBC))
    a.emit(lfs_word(0, 1, 0x98))
    a.emit(lfs_word(1, 1, 0xF8))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(lfs_word(1, 1, 0xF8))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0xC0))
    a.emit(lwz(11, 0xF4, 1))
    a.emit(stw(11, 0xC8, 1))
    a.emit(stw(11, 0xCC, 1))
    a.emit(lwz(11, 0xEC, 1))
    a.emit(stw(11, 0xD0, 1))
    a.emit(lis_word(11, 0x4150))  # 13.0
    a.emit(stw(11, 0xC4, 1))
    a.emit(stw(11, 0xD4, 1))
    a.emit(lwz(3, 0xB4, 1))
    a.bl("drawslice")
    # BL corner (right after bottom strip: dest y/h and src x/y/h
    # slots still hold bottom-strip values): dest (bg.x, bottomY,
    # 21, 13), src (0,0,21,13)
    a.emit(lfs_word(0, 1, 0x90))
    a.emit(stfs_word(0, 1, 0xB8))
    a.emit(lis_word(11, 0x41A8))
    a.emit(stw(11, 0xC0, 1))
    a.emit(stw(11, 0xD0, 1))
    a.emit(lwz(3, 0xD8, 1))
    a.bl("drawslice")
    # BR corner: dest x = bg.x+bg.w-21, src x = 21 (rest as BL)
    a.emit(lfs_word(0, 1, 0x90))
    a.emit(lfs_word(1, 1, 0x98))
    a.emit(fadds_word(0, 0, 1))
    a.emit(lfs_word(1, 1, 0xF8))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0xB8))
    a.emit(lis_word(11, 0x41A8))
    a.emit(stw(11, 0xC8, 1))
    a.emit(lwz(3, 0xD8, 1))
    a.bl("drawslice")
    # top strip: dest (bg.x+21, bg.y, bg.w-42, 7), src (0,31,8,7)
    # (image rows 0..6 top-origin); x/w recomputed (BL/BR used slots)
    a.emit(lfs_word(0, 1, 0x90))
    a.emit(lfs_word(1, 1, 0xF8))
    a.emit(fadds_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0xB8))
    a.emit(lfs_word(0, 1, 0x98))
    a.emit(lfs_word(1, 1, 0xF8))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(lfs_word(1, 1, 0xF8))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0xC0))
    a.emit(lfs_word(0, 1, 0x94))
    a.emit(stfs_word(0, 1, 0xBC))
    a.emit(lwz(11, 0xF4, 1))
    a.emit(stw(11, 0xC8, 1))
    a.emit(lwz(11, 0xEC, 1))
    a.emit(stw(11, 0xD0, 1))
    a.emit(lis_word(11, 0x41F8))  # 31.0 (0x41F80000)
    a.emit(stw(11, 0xCC, 1))
    a.emit(lis_word(11, 0x40E0))  # 7.0
    a.emit(stw(11, 0xC4, 1))
    a.emit(stw(11, 0xD4, 1))
    a.emit(lwz(3, 0xB4, 1))
    a.bl("drawslice")
    # TL corner: dest (bg.x, bg.y, 21, 7), src (0,31,21,7)
    # (src.x=0 still in 0xC8 from top strip)
    a.emit(lfs_word(0, 1, 0x90))
    a.emit(stfs_word(0, 1, 0xB8))
    a.emit(lis_word(11, 0x41A8))
    a.emit(stw(11, 0xC0, 1))
    a.emit(stw(11, 0xD0, 1))
    a.emit(lwz(3, 0xD8, 1))
    a.bl("drawslice")
    # TR corner: dest x = bg.x+bg.w-21, src x = 21 (rest as TL)
    a.emit(lfs_word(0, 1, 0x90))
    a.emit(lfs_word(1, 1, 0x98))
    a.emit(fadds_word(0, 0, 1))
    a.emit(lfs_word(1, 1, 0xF8))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0xB8))
    a.emit(lis_word(11, 0x41A8))
    a.emit(stw(11, 0xC8, 1))
    a.emit(lwz(3, 0xD8, 1))
    a.bl("drawslice")
    # fetch bar caps/fill images (kind 108, subfield 0x200)
    a.emit(addi(10, 0, 108))
    a.emit(addi(11, 0, 0x200))
    a.bl("fetch_kind")
    a.emit(stw(3, 0xB0, 1))
    a.emit(addi(10, 0, 108))
    a.emit(addi(11, 0, 0x2200))
    a.bl("fetch_kind")
    a.emit(stw(3, 0xB4, 1))
    # Bar: 1px caps at both ends + tiled 8x10 fill between them.
    # Puma draws left cap col0 at bar.x, right cap col1 at
    # bar.x+bar.w-1, and an 8px tiled fill covering bar.x+1 ..
    # bar.x+bar.w-2 (tile col0 at bar.x+1, full 10 rows incl. alpha).
    # Common src (0,0,w,10), dest y=bar.y, dest h=bar.h.
    a.emit(lwz(11, 0xF4, 1))
    a.emit(stw(11, 0xC8, 1))
    a.emit(stw(11, 0xCC, 1))
    a.emit(lwz(11, 0xE8, 1))
    a.emit(stw(11, 0xD4, 1))
    a.emit(lfs_word(0, 1, 0x84))
    a.emit(stfs_word(0, 1, 0xBC))
    a.emit(lfs_word(0, 1, 0x8C))
    a.emit(stfs_word(0, 1, 0xC4))
    # caps left: dest (bar.x, bar.y, 1, bar.h), src (0,0,1,10)
    a.emit(lwz(11, 0xF0, 1))
    a.emit(stw(11, 0xC0, 1))
    a.emit(stw(11, 0xD0, 1))
    a.emit(lfs_word(0, 1, 0x80))
    a.emit(stfs_word(0, 1, 0xB8))
    a.emit(lwz(3, 0xB0, 1))
    a.bl("drawslice")
    # end = bar.x + bar.w - 1; caps right dest x = end
    a.emit(lfs_word(0, 1, 0x80))
    a.emit(lfs_word(1, 1, 0x88))
    a.emit(fadds_word(0, 0, 1))
    a.emit(lfs_word(1, 1, 0xF0))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0x124))
    a.emit(stfs_word(0, 1, 0xB8))
    a.emit(lwz(3, 0xB0, 1))
    a.bl("drawslice")
    # fill: tiled 8px from bar.x+1 to end (0x124)
    a.emit(lfs_word(0, 1, 0x80))
    a.emit(lfs_word(1, 1, 0xF0))
    a.emit(fadds_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0x120))
    a.emit(lwz(3, 0xB4, 1))
    a.bl("tileslice")
    a.b("caveI_done")
    a.label("caveI_orig")
    for i, reg in enumerate(range(3, 10)):
        a.emit(lwz(reg, 0x40 + 4 * i, 1))
    a.emit(lwz(12, 0x64, 1))
    a.emit(bl_word(a.cur, a.cur + 4))
    a.emit(mflr(11))
    a.emit(addi(0, 11, 12))  # return address of the bl right below
    a.bl(DRAW_BORDER + 4)
    a.b("caveI_done")
    # drawslice(r3=img): drawInRect:dest(0xB8):fromRect:src(0xC8):
    # operation:2 fraction:1 with CTM flipped around the dest centre
    # so the image appears upright in this flipped context (same
    # recipe as the tab-bar draws).  img/ctx/return-LR are kept in
    # frame slots 0x130/0x134/0x138: callee-saved regs (r28-r30)
    # must NOT be touched here, drawRect keeps `self` in r29 across
    # the _drawBorder call (clobbering it sends drawRect's next
    # message to the slice image: "-[NSImage _hasTabs]" crash).
    a.label("drawslice")
    a.emit(mflr(11))
    a.emit(stw(11, 0x138, 1))  # return LR
    a.emit(stw(3, 0x130, 1))  # img
    a.load_cell(3, CLS_GRAPHICS_CONTEXT)
    a.load_cell(4, SEL_CURRENT_CONTEXT)
    a.bl(STUB_MSGSEND)
    a.load_cell(4, SEL_GRAPHICS_PORT)
    a.bl(STUB_MSGSEND)
    a.emit(stw(3, 0x134, 1))  # ctx
    a.emit(lwz(3, 0x134, 1))
    a.bl(STUB_SAVE_GSTATE)
    a.emit(lwz(3, 0x134, 1))
    a.emit(lfs_word(1, 1, 0xF4))
    a.emit(lfs_word(2, 1, 0xBC))
    a.emit(fadds_word(2, 2, 2))
    a.emit(lfs_word(3, 1, 0xC4))
    a.emit(fadds_word(2, 2, 3))
    a.bl(STUB_TRANSLATE_CTM)
    a.emit(lwz(3, 0x134, 1))
    a.emit(lfs_word(1, 1, 0xF0))
    a.emit(lfs_word(2, 1, 0xFC))
    a.bl(STUB_SCALE_CTM)
    a.emit(lwz(3, 0x130, 1))
    a.load_cell(4, SEL_DRAWINRECT_CELL)
    a.emit(lwz(5, 0xB8, 1))
    a.emit(lwz(6, 0xBC, 1))
    a.emit(lwz(7, 0xC0, 1))
    a.emit(lwz(8, 0xC4, 1))
    a.emit(lwz(9, 0xC8, 1))
    a.emit(lwz(10, 0xCC, 1))
    a.emit(lwz(11, 0xD0, 1))
    a.emit(stw(11, 56, 1))
    a.emit(lwz(11, 0xD4, 1))
    a.emit(stw(11, 60, 1))
    a.emit(addi(0, 0, 2))
    a.emit(stw(0, 64, 1))
    a.emit(lfs_word(1, 1, 0xF0))
    a.bl(STUB_MSGSEND)
    a.emit(lwz(3, 0x134, 1))
    a.bl(STUB_RESTORE_GSTATE)
    a.emit(lwz(11, 0x138, 1))
    a.emit(0x7D6803A6)  # mtlr r11
    a.emit(blr_word())
    # tileslice(r3=img, 0x120=x start, 0x124=end): draw 8px tiles
    # from x to end using dest/src rects at 0xB8..0xD4 (dest.y/h and
    # src.h pre-set; src.x/y=0, tile 8px, last partial clipped).
    # Frame slots: 0x108=8.0, 0x10C=img, 0x110=saved LR.
    a.label("tileslice")
    a.emit(mflr(11))
    a.emit(stw(11, 0x110, 1))
    a.emit(stw(3, 0x10C, 1))
    a.emit(lis_word(11, 0x4100))
    a.emit(stw(11, 0x108, 1))  # 8.0
    a.emit(lwz(11, 0xF4, 1))
    a.emit(stw(11, 0xC8, 1))  # src.x = 0
    a.emit(stw(11, 0xCC, 1))  # src.y = 0
    a.emit(lfs_word(1, 1, 0x108))
    a.emit(lfs_word(0, 1, 0x124))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0x128))  # limit = end - 8
    a.label("tileslice_loop")
    a.emit(lfs_word(0, 1, 0x128))
    a.emit(lfs_word(1, 1, 0x120))
    a.emit(0xFC000800)  # fcmpu cr0, f0 (limit), f1 (x)
    a.blt("tileslice_done")
    a.bun("tileslice_done")
    a.emit(lfs_word(0, 1, 0x120))
    a.emit(stfs_word(0, 1, 0xB8))
    a.emit(lwz(11, 0x108, 1))
    a.emit(stw(11, 0xC0, 1))
    a.emit(stw(11, 0xD0, 1))
    a.emit(lwz(3, 0x10C, 1))
    a.bl("drawslice")
    a.emit(lfs_word(0, 1, 0x120))
    a.emit(lfs_word(1, 1, 0x108))
    a.emit(fadds_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0x120))
    a.b("tileslice_loop")
    a.label("tileslice_done")
    a.emit(lfs_word(1, 1, 0x120))
    a.emit(lfs_word(0, 1, 0x124))
    a.emit(0xFC010000)  # fcmpu cr0, f1 (x), f0 (end)
    a.bge("tileslice_end")
    a.emit(fsubs_word(0, 0, 1))  # width = end - x
    a.emit(stfs_word(0, 1, 0xC0))
    a.emit(stfs_word(0, 1, 0xD0))
    a.emit(stfs_word(1, 1, 0xB8))  # dest.x = x
    a.emit(lwz(3, 0x10C, 1))
    a.bl("drawslice")
    a.label("tileslice_end")
    a.emit(lwz(11, 0x110, 1))
    a.emit(0x7D6803A6)  # mtlr r11
    a.emit(blr_word())
    # Cave J: _drawThemeTab:withState:inRect: intercept for top tabs.
    # Puma/Jaguar draw continuous raised tabs from the theme images:
    #  - caps 106 (28x27 selected) / 107 (24x25 unselected): left half
    #    (cols 0..capW/2) at rect.x and right half (cols capW/2..)
    #    at rect.x+rect.w-capW/2, full image height, top at rect.y-var
    #    (x=700 in tabwin probe coords; both kinds share the same top).
    #  - fill 8x27 / 8x25 tiled in 8px slices from rect.x+capW/2 to
    #    rect.x+rect.w-capW/2 (full image height: translucent tile
    #    rows 0/1 and bottom row 26 composite over the bar like Puma).
    # All draws go through drawslice (NSImage drawInRect:fromRect: with
    # CTM flip) so alpha compositing matches Puma; the old NSColor
    # pattern fill mishandled the translucent tile rows.  No label draw:
    # NSTabView draws labels itself after _drawThemeTab: returns.
    # Non-top tabs fall through to the original.
    # Entry ABI: r3=self, r4=sel, r5=item, r6=state, r7-r10=inRect.
    # Frame 0x140: 0x70 self, 0x78 item, 0x94 saved r12, 0x98 var,
    # 0x9C kind, 0xA0 tabRect(x,y,w,h), 0xB0 top, 0xB8 dest, 0xC8 src,
    # 0xD8 capsImg, 0xDC fillImg, 0xE0 1.0, 0xE4 capW, 0xE8 imgH,
    # 0xEC half, 0xF0 1.0, 0xF4 0.0, 0xF8 pressed part, 0xFC -1.0,
    # 0x100 endx, 0x104 limit; drawslice uses 0x130/0x134/0x138.
    a.label("caveJ")
    a.emit(mflr(0))
    a.emit(stw(0, 8, 1))
    a.emit(stwu(1, -0x140, 1))
    a.emit(stw(3, 0x70, 1))
    a.emit(stw(5, 0x78, 1))
    a.emit(stw(12, 0x94, 1))
    a.emit(addi(11, 0, 0))
    a.emit(stw(11, 0xF4, 1))  # 0.0
    a.emit(lis_word(11, 0x3F80))
    a.emit(stw(11, 0xF0, 1))  # 1.0 (drawslice scale x)
    a.emit(stw(11, 0xE0, 1))  # 1.0 (selected top offset)
    a.emit(lis_word(11, 0xBF80))
    a.emit(stw(11, 0xFC, 1))  # -1.0
    # top tabs only? tabViewType ivar at self+0x5c must be 0
    a.emit(lwz(11, 0x70, 1))
    a.emit(lwz(11, 0x5C, 11))
    a.emit(cmpwi(11, 0))
    a.bne("caveJ_orig")
    # tabRect via caveH (adjusted rect to 0xA0); r12 already holds
    # the _drawThemeTab anchor 0x93996A00, so reach 0x93996820 directly
    a.emit(addi(12, 12, -(0x93996A00 - 0x93996820)))
    a.emit(addi(3, 1, 0xA0))
    a.emit(lwz(4, 0x70, 1))
    a.emit(lwz(6, 0x78, 1))
    a.bl("caveH")
    a.emit(lwz(12, 0x94, 1))
    # Item state at +0x1C: 0 = selected, 1 = unselected, 2 = pressed.
    # var = (state == 0) ? 1 : 0: kind = 107 - var (106 selected /
    # 107 unselected or pressed).  Pressed uses kind 107 theme part 2
    # (darker pressed art) with var 0 geometry and variation 0; part is
    # (state & 2), stored in scratch slot 0xF8.  (state 2^xor 1 was a
    # bogus var 3 -> kind 104; Puma instead selects part 2.)
    a.emit(lwz(11, 0x78, 1))
    a.emit(lwz(11, 0x1C, 11))
    a.emit((28 << 26) | (11 << 21) | (10 << 16) | 2)  # andi. r10,r11,2
    a.emit(stw(10, 0xF8, 1))  # pressed part = state & 2
    a.emit((8 << 26) | (11 << 21) | (11 << 16) | 2)  # subfic r11,r11,2
    a.emit(srwi_word(11, 11, 1))  # var = (2 - state) >> 1
    a.emit(stw(11, 0x98, 1))
    # variation for the theme art: selected tab uses 1 when the window
    # is key and the app active, 7 when inactive; unselected uses 0.
    # Same key/active checks as caveI (NSView window ivar +0x30,
    # NSWindow flags +0x70 bit 0x08000000, NSApp+0x34 bit
    # 0x20000000); NSApp global via r12 anchor 0x93996A00.
    a.emit(cmpwi(11, 0))
    a.beq("caveJ_var_store")  # unselected: r11 already 0
    a.emit(lwz(10, 0x70, 1))
    a.emit(lwz(11, 0x30, 10))
    a.emit(lwz(11, 0x70, 11))
    a.emit(0x74000000 | (11 << 21) | 0x0800)  # andis. r0,r11,0x800
    a.emit(addi(11, 0, 7))
    a.beq("caveJ_var_store")
    delta = 0xA3789078 - 0x93996A00
    hi = ((delta + 0x8000) >> 16) & 0xFFFF
    lo = delta - (hi << 16)
    a.emit(addis(12, 12, hi))
    a.emit(addi(12, 12, lo))
    a.emit(lwz(12, 0, 12))
    a.emit(lwz(12, 0x34, 12))
    a.emit(0x74000000 | (12 << 21) | 0x2000)  # andis. r0,r12,0x2000
    a.beq("caveJ_var_store")
    a.emit(addi(11, 0, 1))
    a.label("caveJ_var_store")
    a.emit(stw(11, 0x104, 1))
    a.emit(lwz(11, 0x98, 1))
    a.emit(addi(3, 0, 107))
    a.emit(subf_word(3, 11, 3))  # kind = 107 - var (106 sel / 107 un)
    a.emit(stw(3, 0x9C, 1))
    # fetch caps image (kind, part = 0 or 2, subfield 0x200, var/variation)
    a.emit(lwz(3, 0x9C, 1))
    a.emit(lwz(4, 0xF8, 1))
    a.emit(addi(5, 0, 0x200))
    a.emit(addi(6, 0, 0))
    a.emit(lwz(7, 0x104, 1))
    a.bl(TAB_CAPS_WRAPPER)
    a.emit(stw(3, 0xD8, 1))
    # fetch fill colour then its patternImage (8x27 / 8x25 tile);
    # pressed part 2; inactive selected foreground fill uses theme part 3
    a.emit(lwz(3, 0x9C, 1))
    a.emit(lwz(4, 0xF8, 1))
    a.emit(addi(5, 0, 0x200))
    a.emit(lwz(6, 0x104, 1))
    a.emit(cmpwi(6, 7))
    a.bne("caveJ_fillpart")
    a.emit(addi(4, 0, 3))
    a.label("caveJ_fillpart")
    a.bl(TAB_FILL_WRAPPER)
    a.emit(lwz(12, 0x94, 1))
    a.load_cell_r12(4, SEL_PATTERNIMAGE_CELL)
    a.bl(STUB_MSGSEND)
    a.emit(stw(3, 0xDC, 1))
    # per-kind geometry floats from var (1=selected):
    # capW = 24+4v, half = 12+2v, imgH = 25+2v (float-bit arithmetic)
    a.emit(lwz(11, 0x98, 1))
    a.emit(slwi_word(11, 11, 21))  # var * 0x200000
    a.emit(lis_word(3, 0x41C0))
    a.emit(add_word(3, 3, 11))
    a.emit(stw(3, 0xE4, 1))
    a.emit(lis_word(3, 0x4140))
    a.emit(add_word(3, 3, 11))
    a.emit(stw(3, 0xEC, 1))
    a.emit(srwi_word(11, 11, 1))  # var * 0x100000
    a.emit(lis_word(3, 0x41C8))
    a.emit(add_word(3, 3, 11))
    a.emit(stw(3, 0xE8, 1))
    # top = rect.y - var (selected rect sits 1px lower from caveH)
    a.emit(lfs_word(0, 1, 0xA4))
    a.emit(lwz(11, 0x98, 1))
    a.emit(cmpwi(11, 0))
    a.beq("caveJ_topok")
    a.emit(lfs_word(1, 1, 0xE0))
    a.emit(fsubs_word(0, 0, 1))
    a.label("caveJ_topok")
    a.emit(stfs_word(0, 1, 0xB0))
    # left cap half: dest (rect.x, top, half, imgH), src (0,0,half,imgH)
    a.emit(lfs_word(0, 1, 0xA0))
    a.emit(stfs_word(0, 1, 0xB8))
    a.emit(lfs_word(0, 1, 0xB0))
    a.emit(stfs_word(0, 1, 0xBC))
    a.emit(lwz(11, 0xEC, 1))
    a.emit(stw(11, 0xC0, 1))
    a.emit(stw(11, 0xD0, 1))
    a.emit(lwz(11, 0xE8, 1))
    a.emit(stw(11, 0xC4, 1))
    a.emit(stw(11, 0xD4, 1))
    a.emit(lwz(11, 0xF4, 1))
    a.emit(stw(11, 0xC8, 1))
    a.emit(stw(11, 0xCC, 1))
    a.emit(lwz(3, 0xD8, 1))
    a.bl("drawslice")
    # right cap half: dest (rect.x+rect.w-half, top, half, imgH),
    # src (half,0,half,imgH)
    a.emit(lfs_word(0, 1, 0xA0))
    a.emit(lfs_word(1, 1, 0xA8))
    a.emit(fadds_word(0, 0, 1))
    a.emit(lfs_word(1, 1, 0xEC))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0xB8))
    a.emit(lwz(11, 0xEC, 1))
    a.emit(stw(11, 0xC8, 1))
    a.emit(lwz(3, 0xD8, 1))
    a.bl("drawslice")
    # fill: tiled 8px slices from rect.x+half to rect.x+rect.w-half
    a.emit(lfs_word(0, 1, 0xA0))
    a.emit(lfs_word(1, 1, 0xEC))
    a.emit(fadds_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0x120))  # x = rect.x + half
    a.emit(lfs_word(0, 1, 0xA0))
    a.emit(lfs_word(1, 1, 0xA8))
    a.emit(fadds_word(0, 0, 1))
    a.emit(lfs_word(1, 1, 0xEC))
    a.emit(fsubs_word(0, 0, 1))
    a.emit(stfs_word(0, 1, 0x124))  # end = rect.x + rect.w - half
    a.emit(lwz(3, 0xDC, 1))
    a.bl("tileslice")
    a.label("caveJ_exit")
    a.b("caveI_done")
    a.label("caveJ_orig")
    a.b("caveJ_doorig")
    a.label("caveJ_doorig")
    # entry args (r3-r10) are untouched on this path: the branch here
    # precedes every instruction that writes them.  r12 is still the
    # _drawThemeTab PIC anchor (0x93996A00).
    cont = a.cur + 12
    delta = cont - 0x93996A00
    hi = (delta + 0x8000) >> 16
    lo = delta - (hi << 16)
    a.emit(addis(11, 12, hi))
    a.emit(addi(0, 11, lo))
    a.bl(TAB_DRAW_ENTRY + 4)
    a.b("caveJ_exit")
    a.label("caveI_done")
    a.emit(lwz(0, 0x148, 1))
    a.emit(addi(1, 1, 0x140))
    a.emit(0x7C0803A6)  # mtlr r0
    a.emit(blr_word())
    literals = b""  # shadow constants are now loaded as immediates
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
    _fo = DRAW_BORDER - TEXT_VMADDR
    if struct.unpack_from(">I", out, _fo)[0] != 0x7C0802A6:
        raise SystemExit("Unexpected bytes at _drawBorder:inRect: entry")
    struct.pack_into(">I", out, _fo, b_word(DRAW_BORDER, cave_labels["caveI"]))
    _fo = TAB_DRAW_ENTRY - TEXT_VMADDR
    if struct.unpack_from(">I", out, _fo)[0] != 0x7C400026:
        raise SystemExit("Unexpected bytes at _drawThemeTab entry")
    struct.pack_into(">I", out, _fo, b_word(TAB_DRAW_ENTRY, cave_labels["caveJ"]))
    _fo = TAB_RECT_ENTRY - TEXT_VMADDR
    if struct.unpack_from(">I", out, _fo)[0] != 0x7C0802A6:
        raise SystemExit("Unexpected bytes at _tabRectForTabViewItem entry")
    struct.pack_into(">I", out, _fo, b_word(TAB_RECT_ENTRY, cave_labels["caveH"]))
    for va, (expected, new_word) in TAB_WORD_SITES.items():
        fo = va - TEXT_VMADDR
        got = struct.unpack_from(">I", out, fo)[0]
        if got != expected:
            raise SystemExit(f"Unexpected bytes at AppKit {va:#x}: {got:#x}")
        struct.pack_into(">I", out, fo, new_word)
    fo = KEY_REDRAW_SEL_SITE - TEXT_VMADDR
    if struct.unpack_from(">I", out, fo)[0] != KEY_REDRAW_SEL_OLD:
        raise SystemExit(f"Unexpected bytes at AppKit {KEY_REDRAW_SEL_SITE:#x}")
    struct.pack_into(">I", out, fo, lwz(4, KEY_REDRAW_SEL_NEW_DISP, 4))
    fo = KEY_REDRAW_ARG_SITE - TEXT_VMADDR
    if struct.unpack_from(">I", out, fo)[0] != KEY_REDRAW_ARG_OLD:
        raise SystemExit(f"Unexpected bytes at AppKit {KEY_REDRAW_ARG_SITE:#x}")
    struct.pack_into(">I", out, fo, KEY_REDRAW_ARG_NEW)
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
