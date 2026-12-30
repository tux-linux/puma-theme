#!/usr/bin/env python3
r"""Prepare Puma's 10.1 Dock background for Tiger's Dock.app.

Tiger's Dock (like Jaguar's) replaced Puma's translucent pinstriped
Dock background with a flat fill.  This is the Tiger counterpart of
tools/patch_dock.py: it rasterizes Puma's left/middle/right PDFs to
8x8 RGBA PNG textures (alpha 140/255) and injects a small PPC code
cave (tools/dock_cave_tiger.c, compiled for Tiger's Dock stubs) as a
new __PUMA Mach-O segment, redirecting the Dock background/edge
fill calls:
  - main background fill (0x12e34) -> fill_middle
  - inner edge overlay FillRects (0x130cc) -> nop (done by fill_middle)
  - outer highlight FillRects (0x1326c) -> fill_overlay2
plus the Puma Finder icon as the bundle finder.png (the Dock
Finder item's image source on Tiger, verified by template match).

Usage:
  python3 tools/patch_dock_tiger.py \
      --input TIGER_DOCK_APP \
      --puma-resources PUMA_DOCK_APP/Contents/Resources \
      --output build/stage/Dock
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import shutil
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import patch_dock as _pd  # noqa: E402

ORIG_DOCK_MD5 = "efc65a85f226b722df9b6c6eb43b7991"
SEG_VA = 0xAC000
SEG_SIZE = 0x1000

FILL_MIDDLE_OFF = 0x2F0
FILL_OVERLAY2_OFF = 0x4E0
FILL_INDICATOR_OFF = 0x6F0

# tools/dock_cave_tiger.c __text compiled on Tiger with
# gcc -O2 -fno-pic -c (1344 bytes; only PC-relative internal branches).
CAVE_CODE_B64 = (
    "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"
    "CAOmToAAIA=="
)
CAVE_CODE_SHA256 = "5e9afa775d99589d95b7aa871054e12142f9fbfc1de07f7861aae4faf3db4463"

# Puma Finder icon (from Puma Finder.icns via iconutil icon_128x128.png,
# per-channel colour-corrected (+13/+17/+12, fitted against Puma's own
# Dock rendering) to undo iconutil's darker/bluer 128px synthesis;
# interior pixel diff vs Puma Dock capture: 10.4 meanabs (best of
# iconutil-128 / Lanczos-128 / direct-32 candidates),
# used as the Dock bundle finder.png (Tiger Dock's Finder item image).
FINDER_PNG_B64 = (
    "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"
)
FINDER_PNG_MD5 = "696a2137e49a5a473edd99e179d9b031"


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def enc_bl(src_va: int, target_va: int) -> int:
    diff = target_va - src_va
    if diff % 4:
        raise SystemExit("Unaligned branch target")
    return 0x48000001 | (diff & 0x03FFFFFC)


def patch_binary(data: bytes) -> bytes:
    if md5_bytes(data) != ORIG_DOCK_MD5:
        raise SystemExit(
            f"Unexpected Tiger Dock binary MD5 {md5_bytes(data)} "
            f"(expected {ORIG_DOCK_MD5})"
        )
    code = base64.b64decode(CAVE_CODE_B64)
    if len(code) != 2800 or hashlib.sha256(code).hexdigest() != CAVE_CODE_SHA256:
        raise SystemExit("Embedded Dock cave code does not match source build")
    d = bytearray(data)
    ncmds, sizeofcmds = struct.unpack_from(">II", d, 16)
    lc_off = 28 + sizeofcmds
    if any(d[lc_off : lc_off + 56]):
        raise SystemExit("No space for new Mach-O load command")
    seg_fo = (len(d) + 0xFFF) & ~0xFFF
    lc = struct.pack(
        ">II16sIIIIIIII",
        1,
        56,
        b"__PUMA" + b"\0" * 10,
        SEG_VA,
        SEG_SIZE,
        seg_fo,
        SEG_SIZE,
        7,
        7,
        0,
        0,
    )
    d[lc_off : lc_off + 56] = lc
    struct.pack_into(">II", d, 16, ncmds + 1, sizeofcmds + 56)
    d.extend(b"\0" * (seg_fo - len(d)))
    page = bytearray(SEG_SIZE)
    page[: len(code)] = code
    for off, path in (
        (0xC00, "/System/Library/CoreServices/Dock.app/Contents/Resources/middle.png"),
        (0xC80, "/System/Library/CoreServices/Dock.app/Contents/Resources/left.png"),
        (0xD00, "/System/Library/CoreServices/Dock.app/Contents/Resources/right.png"),
    ):
        raw = path.encode()
        page[off : off + len(raw)] = raw
        page[off + len(raw)] = 0
    d.extend(page)

    patches = [
        (0x12E34, enc_bl(0x12E34, 0x96E28), enc_bl(0x12E34, SEG_VA + FILL_MIDDLE_OFF)),
        (0x130CC, enc_bl(0x130CC, 0x98D18), 0x60000000),
        (0x1326C, enc_bl(0x1326C, 0x98D18), enc_bl(0x1326C, SEG_VA + FILL_OVERLAY2_OFF)),
        # Repaint the running-indicator rectangle with the Puma background
        # layers instead of Dock's white 0.4 copy fill (which shows as a blue
        # square on our translucent background) or leaving it unpainted (which
        # retains the black triangle after an app quits).
        (0x13668, 0x480837C1, enc_bl(0x13668, SEG_VA + FILL_INDICATOR_OFF)),
        (0x1D26C, 0x48079BBD, enc_bl(0x1D26C, SEG_VA + FILL_INDICATOR_OFF)),
    ]
    for va, expected, replacement in patches:
        fo = va - 0x1000
        got = struct.unpack_from(">I", d, fo)[0]
        if got != expected:
            raise SystemExit(f"Unexpected instruction at Dock {va:#x}: {got:#x}")
        struct.pack_into(">I", d, fo, replacement)

    return bytes(d)


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--input", required=True, metavar="APP",
                    help="pristine Tiger 10.4 Dock.app bundle directory")
    ap.add_argument("--puma-resources", required=True, metavar="DIR",
                    help="Puma 10.1 Dock.app Contents/Resources directory")
    ap.add_argument("--output", required=True, metavar="APP",
                    help="output path for the patched Dock.app bundle directory")
    args = ap.parse_args()

    src_bundle = Path(args.input)
    dst_bundle = Path(args.output)
    src_bin = src_bundle / "Contents" / "MacOS" / "Dock"
    if not src_bin.is_file():
        raise SystemExit(f"Missing Dock binary: {src_bin}")
    if dst_bundle.exists():
        shutil.rmtree(dst_bundle)
    shutil.copytree(src_bundle, dst_bundle)
    for p in list(dst_bundle.rglob("*")):
        if p.name.startswith("._") or p.name == "PaxHeader":
            if p.is_dir():
                shutil.rmtree(p)
            else:
                p.unlink()
    out_bin = dst_bundle / "Contents" / "MacOS" / "Dock"
    out_bin.write_bytes(patch_binary(out_bin.read_bytes()))
    out_bin.chmod(0o755)
    with tempfile.TemporaryDirectory(prefix="puma-dock-tiger-") as tmp:
        _pd.build_textures(Path(args.puma_resources),
                           dst_bundle / "Contents" / "Resources", Path(tmp))
    finder_png = base64.b64decode(FINDER_PNG_B64)
    if md5_bytes(finder_png) != FINDER_PNG_MD5:
        raise SystemExit("Embedded finder.png does not match source")
    (dst_bundle / "Contents" / "Resources" / "finder.png").write_bytes(finder_png)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
