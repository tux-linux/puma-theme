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
FILL_OVERLAY2_OFF = 0x4B0

# tools/dock_cave_tiger.c __text compiled on Tiger with
# gcc -O2 -fno-pic -c (1344 bytes; only PC-relative internal branches).
CAVE_CODE_B64 = (
    "kGH/8GAAAABgAAAAYAAAAMAh//BOgAAgYAAAAGAAAAB8CAKmvsH/2FSEEDp8fht4fPo7eDyEAAt9"
    "F0N4kAEACJQh/3B9OUt4fVhTeDtkzwCD5M8AL58AAECeASg8AAAJfKQreDhgAAB8xTN4YABwSDjA"
    "AAB8CQOmfAwDeE6ABCF8dht5QYIBzDwAAAlgAHK4fAkDpnwMA3hOgAQhfHwbeUGCALA8AAAJOIAA"
    "ADigAAA4wAAAYAByqHwJA6Z8DAN4ToAEITwAAAl8fRt4f4PjeGAAcph8CQOmfAwDeE6ABCEvnQAA"
    "QZ4AbDwAP4A8YEEAk+EAUJPhAECT4QBEk+EATJABAEiQAQA8S//++TwAAAl/o+t4/EAIkDiBADw4"
    "4AABYABueHwJA6Z8DAN4ToAEITwAAAl8fxt4f6PreGAAcoh8CQOmfAwDeE6ABCFIAAAIO+AAADwA"
    "AAl+w7N4YABwCHwJA6Z8DAN4ToAEIS+fAACT+wAAQZ4A3GAAAABgAAAAPEAACTwAP4B/w/N4YEJ4"
    "aJABADh8SQOmfEwTeE6ABCE8AAAJOGAAAGAAbmh8CQOmfAwDeE6ABCE8AAAJfH0beH/D83hgAG5Y"
    "f6TreHwJA6Z8DAN4ToAEITxAAAl/5Pt4f8PzeDihADhgQm5IfEkDpnxME3hOgAQhPSAACX9E03h+"
    "5bt4fybLeGEpbih/B8N4f8PzeH0pA6Z9LEt4ToAEITwAAAl/o+t4YACCmHwJA6Z8DAN4ToAEITxA"
    "AAl/w/N4YEJ4SHxJA6Z8TBN4ToAEITghAJCAAQAIusH/2HwIA6ZOgAAgYAAAAGAAAABgAAAAkGH/"
    "8GAAAABgAAAAYAAAAMAB//CQgf/wYAAAAGAAAADBof/w7ABoKtAB//BgAAAAgGH/8E6AACBgAAAA"
    "YAAAAJBh//BgAAAAYAAAAGAAAADAAf/wkIH/8GAAAABgAAAAwaH/8OwAaCjQAf/wYAAAAIBh//BO"
    "gAAgYAAAAGAAAAB8CAKmvsH/0Nvh//h8nSN4fHkbeHzEM3h/o+t4fLwreJABAAiUIf9gfPo7eHzY"
    "M3g+4EAAS///TTyAQEB8dht4f0PTeEv//308oAAKf6freHx7G3h/iON4fwnDeH9K03h/I8t4OMAA"
    "Q2ClyAA4gAAAS//8wX+j63g8gEBAS///BTygAAp/iON4fGcbeH9q23h/I8t4YKXIgDjAAEE9IEAA"
    "OIAAAUv//I1+w7N4PIBAoEv//xE8oAAKf4jjeHxnG3h/att4YKXJADjAAEI9IEAAfyPLeDiAAAJL"
    "//xZPGA/amBj6nRL//wtf6PreDyAP4D/4AiQS//+jX9E03h8fRt4f4PjeJOhADhL//55PIBAQEv/"
    "/rE8gEAAkGEAPH8Dw3hL//6hPIBAQJOhAEiS4QBEkGEAQJOBAEyS4QBQk2EAVH7Ds3hL//59k4EA"
    "XJLhAGCQYQBYk2EAZDxgPwxgY8zNS//7sT2AAAl/I8t4/ED4kPxg+JD8gAiQ/CD4kGGMeFh9iQOm"
    "ToAEIT2AAAl/I8t4OIEAODigAANhjI0YfYkDpk6ABCE4IQCggAEACLrB/9DL4f/4fAgDpk6AACBg"
    "AAAAfAgCpr9h/+Tb4f/4fH0beDxgP3l8myN4fLwreJABAAiUIf+gYGOZmkv/+yk8YD9M/+AIkGBj"
    "zM1L//sZPYAACX+j63j8gAiQYYx4WPwg+JD8QPiQ/GD4kH2JA6ZOgAQhOCEAYD2AAAl/o+t4f2Tb"
    "eIABAAhhjI0Yf4XjeLth/+TL4f/4fYkDpnwIA6ZOgAQg"
)
CAVE_CODE_SHA256 = "e707c3c1d05a48ec9ca9aea6678a9374b3cec75df30d0eb18a8e7201337b0daa"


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
    if len(code) != 1344 or hashlib.sha256(code).hexdigest() != CAVE_CODE_SHA256:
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
        (0x800, "/System/Library/CoreServices/Dock.app/Contents/Resources/middle.png"),
        (0x880, "/System/Library/CoreServices/Dock.app/Contents/Resources/left.png"),
        (0x900, "/System/Library/CoreServices/Dock.app/Contents/Resources/right.png"),
    ):
        raw = path.encode()
        page[off : off + len(raw)] = raw
        page[off + len(raw)] = 0
    d.extend(page)

    patches = [
        (0x12E34, enc_bl(0x12E34, 0x96E28), enc_bl(0x12E34, SEG_VA + FILL_MIDDLE_OFF)),
        (0x130CC, enc_bl(0x130CC, 0x98D18), 0x60000000),
        (0x1326C, enc_bl(0x1326C, 0x98D18), enc_bl(0x1326C, SEG_VA + FILL_OVERLAY2_OFF)),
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
