#!/usr/bin/env python3
r"""Add Puma's push-button text shadow to Jaguar 10.2 AppKit.

Puma 10.1 implements the Aqua push-button drop shadow in AppKit's
`-[NSButtonCell _setTextShadow]` and calls it from
`-[NSButtonCell drawInteriorWithFrame:inView:]` (both the normal direct title
draw and the offscreen cached-title path).  Jaguar 10.2 removed that helper
and the two calls, so Cocoa push buttons (AquaTerm preferences, Mail setup,
etc.) draw without Puma's shadow even though Jaguar still contains the same
CoreGraphics shadow descriptor string and still inlines the equivalent shadow
setup in `-[NSStatusBarButtonCell drawWithFrame:inView:]`.

This tool inserts a small position-independent PowerPC code cave into
AppKit's Mach-O header padding (inside the executable __TEXT segment, before
__text) and redirects the two `_drawCenteredVerticallyInRect:` calls in
`-[NSButtonCell drawInteriorWithFrame:inView:]` through it:

  * if `-[self _hasImage]` is false (a title-only button, matching Puma's
    condition), apply the same `{ Style = Shadow; Height = 2; Radius = 2;
    Azimuth = 90; Ka = 0.6; }` graphics-state shadow that Puma's
    `_setTextShadow` applies;
  * the direct-title path wraps the title draw in
    `+[NSGraphicsContext saveGraphicsState]` / `restoreGraphicsState`,
    matching Puma; the cached-title path sets the shadow inside lockFocus;
  * `_hasImage`, `currentContext`, `graphicsPort`, `saveGraphicsState` and
    `restoreGraphicsState` selectors are read through AppKit's runtime-fixed
    __message_refs cells, and all AppKit addresses are computed PC-relative so
    the patch also works if dyld slides the framework;
  * the parsed shadow style is cached in the existing writable __DATA cell
    used by NSStatusBarButtonCell for the identical descriptor string.

All code uses stack frames large enough for the PPC ABI linkage and parameter
save areas, and preserves all caller arguments and callee-saved registers.

Pressed default push button: on Jaguar (as on Tiger) a held default button
renders light blue like a held normal button, whereas Puma renders it dark
blue.  The rounded-bezel routine's main-thread pulse path fetches two image
pairs (theme-image parts 1 and `state`) and picks/blends by heartbeat phase;
a held default button phase-selects the light second pair.  Redirect the
pulse path's second-pair fetches through cave entries C/D that force part 1
(dark) whenever the tint variation is not 7 (the inactive/gray variation),
so held default buttons render Puma's dark pressed appearance.  The
heartbeat thread's cache-building path is untouched, so the unpressed
default-button pulse still animates, and normal buttons (simple path) are
unaffected.

Usage:
  python3 tools/patch_appkit_jaguar.py \
      --input AppKit-jaguar --output AppKit-patched
"""

from __future__ import annotations

import argparse
import hashlib
import struct

EXPECTED_MD5 = "e374e82118f50ab695ede1174ef1c5f3"
FINAL_MD5 = "c343ba672eb9a54d21fbac72abbb8eba"

TEXT_VMADDR = 0x93070000
CAVE_VMADDR = 0x93070E70          # zero header padding between load cmds and __text
TEXT_SECTION_FILEOFF = 0x18E8     # __text starts here; cave must stay before it

SITE_DIRECT = 0x931014B8          # bl objc_msgSend_stret (direct title draw)
SITE_CACHED = 0x931012F4          # bl objc_msgSend_stret (locked NSImage title draw)
ORIG_DIRECT_WORD = 0x482E2ED5     # bl 0x933e438c
ORIG_CACHED_WORD = 0x482E3099     # bl 0x933e438c

# Rounded-bezel main-thread pulse path: second-pair theme-image fetches
# (caps via wrapper A, fill via wrapper B).  At these sites r3=kind,
# r4=state, r5/r6=tint variation (r6 for A, r5 for B).
SITE_PULSE_CAPS = 0x93105B10      # bl 0x9339d93c (wrapper A)
SITE_PULSE_FILL = 0x93105B24      # bl 0x9339dbdc (wrapper B)
WRAPPER_A = 0x9339D93C
WRAPPER_B = 0x9339DBDC

# Original (unslid) virtual addresses inside Jaguar AppKit.
OBJC_MSGSEND = 0x933E41B8         # __picsymbol_stub for _objc_msgSend
OBJC_STRET = 0x933E438C           # __picsymbol_stub for _objc_msgSend_stret
CGS_READ = 0x933E5838             # CGSReadObjectFromCString
CGS_UNIQUE = 0x933E5814           # CGSUniqueCString
CGS_SETATTR = 0x933E57F0          # CGSSetGStateAttribute

CLS_CELL = 0xA309C6DC             # __cls_refs NSGraphicsContext
SEL_HASIMAGE_CELL = 0xA309A9D0    # __message_refs _hasImage
SEL_CURRENT_CELL = 0xA309BB08     # __message_refs currentContext
SEL_GRAPHICS_CELL = 0xA309BAF8    # __message_refs graphicsPort
SEL_SAVE_CELL = 0xA309BA28        # __message_refs saveGraphicsState
SEL_RESTORE_CELL = 0xA309BA24     # __message_refs restoreGraphicsState

# Existing writable static cache in -[NSStatusBarButtonCell drawWithFrame:inView:]
# for the identical Ka=0.6 shadow descriptor.
CACHE_CELL = 0xA30723AC
SHADOW_LITERAL = 0x93443AB4       # "{ Style = Shadow; ... Ka = 0.6; }" C string
STYLE_KEY = 0x933F44DC            # "Style" C string


def mflr(rd: int) -> int:
    return 0x7C0802A6 | (rd << 21)


def mtlr(rs: int) -> int:
    return 0x7C0803A6 | (rs << 21)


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


def mr(ra: int, rs: int) -> int:
    return (31 << 26) | (rs << 21) | (ra << 16) | (rs << 11) | (444 << 1)


def bl_word(cur: int, target: int) -> int:
    return (18 << 26) | ((target - cur) & 0x03FFFFFC) | 1


def b_word(cur: int, target: int) -> int:
    return (18 << 26) | ((target - cur) & 0x03FFFFFC)


def beq_word(cur: int, target: int) -> int:
    return (16 << 26) | (12 << 21) | (2 << 16) | ((target - cur) & 0xFFFC)


def bne_word(cur: int, target: int) -> int:
    return (16 << 26) | (4 << 21) | (2 << 16) | ((target - cur) & 0xFFFC)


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
        # rd == runtime(cur + 4); add the original-image relative delta.
        delta = target_va - (cur + 4)
        hi = ((delta + 0x8000) >> 16) & 0xFFFF
        lo = delta & 0xFFFF
        self.emit(addis(rd, rd, hi))
        self.emit(addi(rd, rd, lo))

    def load_selector(self, rd: int, cell_va: int) -> None:
        # __message_refs entries are fixed up by libobjc to SEL objects.
        self.load_abs(rd, cell_va)
        self.emit(lwz(rd, 0, rd))

    def branch(self, kind: str, target: str) -> None:
        self.fixups.append((len(self.words), kind, target))
        self.emit(0)

    def beq(self, label: str) -> None:
        self.branch("beq", label)

    def bne(self, label: str) -> None:
        self.branch("bne", label)

    def b(self, label: str) -> None:
        self.branch("b", label)

    def bl(self, target: object) -> None:
        self.fixups.append((len(self.words), "bl", target))
        self.emit(0)

    def finish(self) -> bytes:
        for idx, kind, target in self.fixups:
            cur = self.base + 4 * idx
            if isinstance(target, str):
                tgt = self.labels[target]
            else:
                tgt = int(target)
            if kind == "bl":
                word = bl_word(cur, tgt)
            elif kind == "b":
                word = b_word(cur, tgt)
            elif kind == "beq":
                word = beq_word(cur, tgt)
            elif kind == "bne":
                word = bne_word(cur, tgt)
            else:
                raise ValueError(kind)
            self.words[idx] = word
        return b"".join(struct.pack(">I", w) for w in self.words)


def build_cave() -> tuple[bytes, dict[str, int]]:
    a = Asm(CAVE_VMADDR)

    # Entry A: direct title draw in drawInteriorWithFrame:inView:.
    a.label("caveA")
    a.emit(mflr(0))
    a.emit(stw(0, 8, 1))
    a.emit(stwu(1, -0x80, 1))
    # Keep locals at/above 0x50(r1): PPC ABI reserves linkage + parameter save.
    for i, reg in enumerate(range(3, 10)):
        a.emit(stw(reg, 0x50 + 4 * i, 1))
    a.emit(mr(3, 30))  # r30 == self (NSButtonCell)
    a.load_selector(4, SEL_HASIMAGE_CELL)
    a.bl(OBJC_MSGSEND)
    a.emit(cmpwi(3, 0))
    a.bne("A_no_shadow")
    # +[NSGraphicsContext saveGraphicsState]
    a.load_abs(3, CLS_CELL)
    a.emit(lwz(3, 0, 3))
    a.load_selector(4, SEL_SAVE_CELL)
    a.bl(OBJC_MSGSEND)
    a.bl("set_shadow")
    for i, reg in enumerate(range(3, 10)):
        a.emit(lwz(reg, 0x50 + 4 * i, 1))
    a.bl(OBJC_STRET)
    a.emit(stw(3, 0x6C, 1))
    # +[NSGraphicsContext restoreGraphicsState]
    a.load_abs(3, CLS_CELL)
    a.emit(lwz(3, 0, 3))
    a.load_selector(4, SEL_RESTORE_CELL)
    a.bl(OBJC_MSGSEND)
    a.emit(lwz(3, 0x6C, 1))
    a.b("A_done")
    # _hasImage != 0: leave image buttons unchanged.
    a.label("A_no_shadow")
    for i, reg in enumerate(range(3, 10)):
        a.emit(lwz(reg, 0x50 + 4 * i, 1))
    a.bl(OBJC_STRET)
    a.label("A_done")
    a.emit(lwz(0, 0x88, 1))
    a.emit(addi(1, 1, 0x80))
    a.emit(mtlr(0))
    a.emit(blr_word())

    # Entry B: cached/offscreen title draw while lockFocus is active.
    a.label("caveB")
    a.emit(mflr(0))
    a.emit(stw(0, 8, 1))
    a.emit(stwu(1, -0x80, 1))
    for i, reg in enumerate(range(3, 10)):
        a.emit(stw(reg, 0x50 + 4 * i, 1))
    a.emit(mr(3, 30))
    a.load_selector(4, SEL_HASIMAGE_CELL)
    a.bl(OBJC_MSGSEND)
    a.emit(cmpwi(3, 0))
    a.bne("B_skip")
    a.bl("set_shadow")
    a.label("B_skip")
    for i, reg in enumerate(range(3, 10)):
        a.emit(lwz(reg, 0x50 + 4 * i, 1))
    a.bl(OBJC_STRET)
    a.emit(lwz(0, 0x88, 1))
    a.emit(addi(1, 1, 0x80))
    a.emit(mtlr(0))
    a.emit(blr_word())

    # Shared helper: apply Puma's Ka=0.6 shadow style to the current context.
    a.label("set_shadow")
    a.emit(mflr(0))
    a.emit(stw(0, 8, 1))
    a.emit(stwu(1, -0x60, 1))
    a.load_abs(3, CLS_CELL)
    a.emit(lwz(3, 0, 3))
    a.load_selector(4, SEL_CURRENT_CELL)
    a.bl(OBJC_MSGSEND)
    a.load_selector(4, SEL_GRAPHICS_CELL)
    a.bl(OBJC_MSGSEND)
    a.emit(stw(3, 0x50, 1))  # graphics port
    a.load_abs(11, CACHE_CELL)
    a.emit(lwz(5, 0, 11))
    a.emit(cmpwi(5, 0))
    a.bne("have_shadow")
    a.load_abs(3, SHADOW_LITERAL)
    a.bl(CGS_READ)
    a.emit(mr(5, 3))
    a.load_abs(11, CACHE_CELL)
    a.emit(stw(5, 0, 11))
    a.label("have_shadow")
    a.emit(stw(5, 0x54, 1))  # parsed shadow object
    a.load_abs(3, STYLE_KEY)
    a.bl(CGS_UNIQUE)
    a.emit(mr(4, 3))
    a.emit(lwz(3, 0x50, 1))
    a.emit(lwz(5, 0x54, 1))
    a.bl(CGS_SETATTR)
    a.emit(lwz(0, 0x68, 1))
    a.emit(addi(1, 1, 0x60))
    a.emit(mtlr(0))
    a.emit(blr_word())

    # Entry C: pulse-path second-pair caps fetch (wrapper A).  Force the
    # dark part 1 unless this is the inactive/gray variation (7).
    a.label("caveC")
    a.emit(cmpwi(6, 7))
    a.beq("C_done")
    a.emit(addi(4, 0, 1))
    a.label("C_done")
    a.branch("b", WRAPPER_A)

    # Entry D: pulse-path second-pair fill fetch (wrapper B); the tint
    # variation arrives in r5 here.
    a.label("caveD")
    a.emit(cmpwi(5, 7))
    a.beq("D_done")
    a.emit(addi(4, 0, 1))
    a.label("D_done")
    a.branch("b", WRAPPER_B)

    return a.finish(), a.labels


def fileoff_for_vmaddr(vmaddr: int) -> int:
    # Segments in the pristine Jaguar AppKit Mach-O image.
    for vm, size, fo in (
        (0x93070000, 0x41F000, 0x000000),  # __TEXT
        (0xA3070000, 0x01D000, 0x41F000),  # __DATA
        (0xA308D000, 0x047000, 0x43C000),  # __OBJC
    ):
        if vm <= vmaddr < vm + size:
            return fo + (vmaddr - vm)
    raise SystemExit(f"Address {vmaddr:#x} not in a mapped segment")


def cstring_at(data: bytes, vmaddr: int, max_len: int = 200) -> bytes:
    off = fileoff_for_vmaddr(vmaddr)
    end = data.find(b"\x00", off, off + max_len)
    if end < 0:
        raise SystemExit(f"Unterminated string at {vmaddr:#x}")
    return data[off:end]


def patch(data: bytes) -> bytes:
    md5 = hashlib.md5(data).hexdigest()
    if md5 != EXPECTED_MD5:
        raise SystemExit(
            "Input is not the expected Jaguar 10.2 AppKit binary "
            f"(MD5 {md5}, expected {EXPECTED_MD5})"
        )

    # Verify Mach-O header end and cave space.
    magic, _cpu, _sub, _ft, _ncmds, cmdsize, _flags = struct.unpack_from(
        ">IiiIIII", data, 0
    )
    if magic != 0xFEEDFACE:
        raise SystemExit("Input is not a 32-bit big-endian Mach-O")
    header_end = 28 + cmdsize
    cave_off = CAVE_VMADDR - TEXT_VMADDR
    if header_end != cave_off:
        raise SystemExit(
            f"Unexpected load-command size {cmdsize:#x} (header end {header_end:#x}, "
            f"cave {cave_off:#x})"
        )

    code, labels = build_cave()
    if cave_off + len(code) > TEXT_SECTION_FILEOFF:
        raise SystemExit(
            f"Code cave ({len(code)} bytes) does not fit before __text"
        )
    if any(data[cave_off:cave_off + len(code)]):
        raise SystemExit("Header padding code cave is not zero")

    # Verify original call sites and fake symbols/strings used by the cave.
    for addr, expected, label in (
        (SITE_DIRECT, ORIG_DIRECT_WORD, "direct title call"),
        (SITE_CACHED, ORIG_CACHED_WORD, "cached title call"),
        (SITE_PULSE_CAPS, bl_word(SITE_PULSE_CAPS, WRAPPER_A),
         "pulse-path caps fetch"),
        (SITE_PULSE_FILL, bl_word(SITE_PULSE_FILL, WRAPPER_B),
         "pulse-path fill fetch"),
    ):
        word = struct.unpack_from(">I", data, addr - TEXT_VMADDR)[0]
        if word != expected:
            raise SystemExit(
                f"Unexpected instruction at {addr:#x} ({label}): "
                f"{word:#08x}, expected {expected:#08x}"
            )

    expected_strings = {
        SHADOW_LITERAL: (
            b"{ Style = Shadow; Height = 2; Radius = 2; "
            b"Azimuth = 90; Ka = 0.6; }"
        ),
        STYLE_KEY: b"Style",
    }
    for addr, expected in expected_strings.items():
        got = cstring_at(data, addr)
        if got != expected:
            raise SystemExit(
                f"Unexpected string at {addr:#x}: {got!r}, expected {expected!r}"
            )

    expected_refs = {
        CLS_CELL: b"NSGraphicsContext",
        SEL_HASIMAGE_CELL: b"_hasImage",
        SEL_CURRENT_CELL: b"currentContext",
        SEL_GRAPHICS_CELL: b"graphicsPort",
        SEL_SAVE_CELL: b"saveGraphicsState",
        SEL_RESTORE_CELL: b"restoreGraphicsState",
    }
    for cell, expected in expected_refs.items():
        ptr = struct.unpack_from(">I", data, fileoff_for_vmaddr(cell))[0]
        got = cstring_at(data, ptr)
        if got != expected:
            raise SystemExit(
                f"Unexpected reference cell at {cell:#x}: {got!r}, "
                f"expected {expected!r}"
            )
    cache_off = fileoff_for_vmaddr(CACHE_CELL)
    if data[cache_off:cache_off + 4] != b"\x00\x00\x00\x00":
        raise SystemExit("Shadow cache cell is not initially zero")

    out = bytearray(data)
    out[cave_off:cave_off + len(code)] = code
    # Redirect both title-draw calls to the new cave entries.
    struct.pack_into(
        ">I", out, SITE_DIRECT - TEXT_VMADDR,
        bl_word(SITE_DIRECT, labels["caveA"]),
    )
    struct.pack_into(
        ">I", out, SITE_CACHED - TEXT_VMADDR,
        bl_word(SITE_CACHED, labels["caveB"]),
    )
    struct.pack_into(
        ">I", out, SITE_PULSE_CAPS - TEXT_VMADDR,
        bl_word(SITE_PULSE_CAPS, labels["caveC"]),
    )
    struct.pack_into(
        ">I", out, SITE_PULSE_FILL - TEXT_VMADDR,
        bl_word(SITE_PULSE_FILL, labels["caveD"]),
    )
    result = bytes(out)
    got = hashlib.md5(result).hexdigest()
    if got != FINAL_MD5:
        raise SystemExit(f"Patched AppKit MD5 {got}, expected {FINAL_MD5}")
    return result


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "--input",
        required=True,
        metavar="PATH",
        help="pristine Jaguar 10.2 AppKit binary "
             "(MD5 e374e82118f50ab695ede1174ef1c5f3)",
    )
    ap.add_argument(
        "--output",
        required=True,
        metavar="PATH",
        help="output path for the AppKit binary with push-button text shadows",
    )
    args = ap.parse_args()
    with open(args.input, "rb") as fh:
        data = fh.read()
    patched = patch(data)
    with open(args.output, "wb") as fh:
        fh.write(patched)
    print(f"Wrote {args.output} ({len(patched)} bytes)")
    print(f"MD5 {hashlib.md5(patched).hexdigest()}")
    print(
        "Patched AppKit NSButtonCell title draws via code cave at "
        f"{CAVE_VMADDR:#x} "
        f"(call sites {SITE_DIRECT:#x}, {SITE_CACHED:#x})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
