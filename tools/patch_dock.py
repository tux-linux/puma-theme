#!/usr/bin/env python3
r"""Prepare Puma's 10.1 Dock background for Jaguar's Dock.app.

Jaguar's Dock replaced Puma's translucent pinstriped Dock background with a
flat fill.  Puma's Dock used three 8x8 PDF textures (left.pdf/middle.pdf/
right.pdf) with baked 0.55 alpha plus two solid edge overlays; Jaguar 10.2
still contains the CGPattern helpers and PDF/PNG CGImage code needed to draw
the same layers.  This tool:

  * copies the pristine Jaguar Dock.app bundle;
  * rasterizes Puma's left/middle/right PDFs to 8x8 RGBA PNG textures (alpha
    140/255, matching Puma's CGSetAlpha(0.55)) and applies the pattern phase /
    edge column placement needed by the Dock window;
  * injects a small PPC code cave as a new __PUMA Mach-O segment (built from
    tools/dock_cave.c) that creates the CGPatterns once and fills the Dock
    background/edge layers;
  * redirects the Dock's background/edge fill calls to that code:
      - main background fill -> fill_middle (middle/left/right patterns plus
        Puma's grey edge overlay)
      - old inner-edge overlay call -> nop (now done inside fill_middle)
      - outer highlight fill -> fill_overlay2 (Puma's 0.975/0.8 white edge).

The resulting rendering uses Puma's actual texture pixels and the same
compositing constants as Puma's Dock, while keeping Jaguar's Dock executable
and features.

Usage:
  python3 tools/patch_dock.py \
      --input JAGUAR_DOCK_APP \
      --puma-resources PUMA_DOCK_APP/Contents/Resources \
      --output build/stage/Dock
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import shutil
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path

ORIG_DOCK_MD5 = "bd6348ff2a35841d54325cf00381e7af"
SEG_VA = 0x40000
SEG_FILE_OFFSET = 0x37000
SEG_SIZE = 0x1000

# Symbols in tools/dock_cave.c after compiling with Puma cc -O2 -fno-pic -c.
FILL_MIDDLE_OFF = 0x2B0
FILL_OVERLAY2_OFF = 0x4EC

# tools/dock_cave.c .text (1416 bytes); no relocations, no .const references.
CAVE_CODE_B64 = (
    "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"
)
CAVE_CODE_SHA256 = "6930fb8a34fa36010aee97c73d9a4d4c9830490c9d5068d1debdbfe5543e6d96"

PNG_ALPHA = 140  # round(0.55 * 255), Puma's Dock pattern alpha

# Puma PDFs are embedded 8x8 RGB images; sips renders them at their PDF size.
# MD5s of Puma 10.1 Dock.app Resources files used here:
PUMA_PDF_MD5 = {
    "left.pdf": "9163a5d51b47447428c86509c10fb46b",
    "middle.pdf": "bdfd98566d047a6815c14c0040d0afa4",
    "right.pdf": "2f1a8085b757bb6784d17c037072a1b3",
}


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def md5_file(path: Path) -> str:
    return md5_bytes(path.read_bytes())


def png_decode_rgb(data: bytes):
    """Decode an 8-bit RGB/RGBA PNG into an 8x8 RGB pixel matrix."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit("sips output is not a PNG")
    pos = 8
    idat = b""
    width = height = bit_depth = color_type = None
    while pos + 8 <= len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        ctype = data[pos + 4 : pos + 8]
        chunk = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, _, _, interlace = struct.unpack(
                ">IIBBBBB", chunk
            )
            if bit_depth != 8 or interlace != 0 or color_type not in (2, 6):
                raise SystemExit(
                    f"Unexpected PNG format from sips: depth={bit_depth} "
                    f"color={color_type} interlace={interlace}"
                )
        elif ctype == b"IDAT":
            idat += chunk
        elif ctype == b"IEND":
            break
    if not width or not height:
        raise SystemExit("PNG missing IHDR/IDAT")
    bpp = 3 if color_type == 2 else 4
    raw = zlib.decompress(idat)
    stride = width * bpp
    rows = []
    prev = bytearray(stride)
    p = 0
    for _ in range(height):
        f = raw[p]
        p += 1
        line = bytearray(raw[p : p + stride])
        p += stride
        if f == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif f == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif f == 3:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif f == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                pa = abs(b - c)
                pb = abs(a - c)
                pc = abs(a + b - 2 * c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 0xFF
        elif f != 0:
            raise SystemExit(f"Unsupported PNG filter {f}")
        prev = line
        rows.append(
            [tuple(line[c * bpp : c * bpp + 3]) for c in range(width)]
        )
    return width, height, rows


def png_write_rgba(path: Path, pixels) -> None:
    h = len(pixels)
    w = len(pixels[0])
    raw = bytearray()
    for row in pixels:
        raw.append(0)
        for r, g, b, a in row:
            raw.extend((r, g, b, a))

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )

    out = b"\x89PNG\r\n\x1a\n"
    out += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
    out += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    out += chunk(b"IEND", b"")
    path.write_bytes(out)


def render_pdf_rgb(pdf: Path, work: Path):
    out = work / (pdf.stem + ".png")
    proc = subprocess.run(
        ["/usr/bin/sips", "-s", "format", "png", str(pdf), "--out", str(out)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode != 0:
        raise SystemExit(f"sips failed for {pdf}: {proc.stderr.decode()}")
    w, h, rows = png_decode_rgb(out.read_bytes())
    if (w, h) != (8, 8):
        raise SystemExit(f"Unexpected raster size for {pdf}: {w}x{h}")
    return rows


def build_textures(resources: Path, out_resources: Path, work: Path) -> None:
    src = {}
    for name, expected in PUMA_PDF_MD5.items():
        p = resources / name
        if not p.is_file():
            raise SystemExit(f"Missing Puma Dock resource: {p}")
        got = md5_file(p)
        if got != expected:
            raise SystemExit(
                f"Unexpected Puma {name} MD5 {got} (expected {expected})"
            )
        src[name[:-4]] = render_pdf_rgb(p, work)

    def tile(fn):
        return [[fn(r, c) for c in range(8)] for r in range(8)]

    # Base middle tile: rotate one row down to match Puma's CGSetHalftonePhase.
    middle = tile(lambda r, c: src["middle"][(r - 1) % 8][c])
    # Left edge strip: Puma's left.pdf row phase is +4 rows relative to base
    # at the strip; tile columns 3/4 are the two screen pixels at x=+3/+4.
    def left_px(r, c):
        orow = (r + 3) % 8
        if c == 3:
            return src["left"][orow][0]
        if c == 4:
            return src["left"][orow][1]
        return src["left"][orow][c]
    left = tile(left_px)
    # Right edge strip: at local x = width-5..width-4 the pattern uses tile
    # columns 5/6; map them to right.pdf's shaded right-edge columns 6/7.
    def right_px(r, c):
        orow = (r + 3) % 8
        if c == 5:
            return src["right"][orow][6]
        if c == 6:
            return src["right"][orow][7]
        return src["right"][orow][c]
    right = tile(right_px)
    out_resources.mkdir(parents=True, exist_ok=True)
    for name, mat in (("left", left), ("middle", middle), ("right", right)):
        pixels = [
            [mat[r][c] + (PNG_ALPHA,) for c in range(8)] for r in range(8)
        ]
        png_write_rgba(out_resources / f"{name}.png", pixels)


def enc_bl(src_va: int, target_va: int) -> int:
    diff = target_va - src_va
    if diff % 4:
        raise SystemExit("Unaligned branch target")
    return 0x48000001 | (diff & 0x03FFFFFC)


def patch_binary(data: bytes) -> bytes:
    if md5_bytes(data) != ORIG_DOCK_MD5:
        raise SystemExit(
            f"Unexpected Jaguar Dock binary MD5 {md5_bytes(data)} "
            f"(expected {ORIG_DOCK_MD5})"
        )
    code = base64.b64decode(CAVE_CODE_B64)
    if len(code) != 1416 or hashlib.sha256(code).hexdigest() != CAVE_CODE_SHA256:
        raise SystemExit("Embedded Dock cave code does not match source build")
    d = bytearray(data)
    ncmds, sizeofcmds = struct.unpack_from(">II", d, 16)
    lc_off = 28 + sizeofcmds
    if any(d[lc_off : lc_off + 56]):
        raise SystemExit("No space for new Mach-O load command")
    lc = struct.pack(
        ">II16sIIIIIIII",
        1,
        56,
        b"__PUMA" + b"\0" * 10,
        SEG_VA,
        SEG_SIZE,
        SEG_FILE_OFFSET,
        SEG_SIZE,
        7,
        7,
        0,
        0,
    )
    d[lc_off : lc_off + 56] = lc
    struct.pack_into(">II", d, 16, ncmds + 1, sizeofcmds + 56)
    if len(d) > SEG_FILE_OFFSET:
        raise SystemExit("Dock binary overlaps new segment file offset")
    d.extend(b"\0" * (SEG_FILE_OFFSET - len(d)))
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

    # Patch background/edge drawing calls.  Verify original instructions first.
    patches = [
        (0x6548, 0x480249C1, enc_bl(0x6548, SEG_VA + FILL_MIDDLE_OFF)),
        (0x68D0, 0x48024625, 0x60000000),  # nop old inner overlay fill
        (0x6B64, 0x48024391, enc_bl(0x6B64, SEG_VA + FILL_OVERLAY2_OFF)),
    ]
    for va, expected, replacement in patches:
        fo = va - 0x1000
        got = struct.unpack_from(">I", d, fo)[0]
        if got != expected:
            raise SystemExit(
                f"Unexpected instruction at Dock {va:#x}: {got:#x}"
            )
        struct.pack_into(">I", d, fo, replacement)

    # Remove the faint blue square Jaguar/Tiger draw behind the running-app
    # triangle (absent on Puma).  This __literal4 RGB (65,105,170)/255 is
    # blended at low alpha over the Dock background, producing the blue box.
    BLUE_LIT_FO = 0x2CFEC
    vals = struct.unpack_from(">3f", d, BLUE_LIT_FO)
    if any(abs(a - b) > 0.002 for a, b in zip(vals, (0.2549, 0.4118, 0.6667))):
        raise SystemExit(f"Unexpected Dock running-indicator blue literal: {vals}")
    struct.pack_into(">3f", d, BLUE_LIT_FO, 0.0, 0.0, 0.0)
    return bytes(d)


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "--input",
        required=True,
        metavar="APP",
        help="pristine Jaguar 10.2 Dock.app bundle directory",
    )
    ap.add_argument(
        "--puma-resources",
        required=True,
        metavar="DIR",
        help="Puma 10.1 Dock.app Contents/Resources directory (left/middle/right.pdf)",
    )
    ap.add_argument(
        "--output",
        required=True,
        metavar="APP",
        help="output path for the patched Dock.app bundle directory",
    )
    args = ap.parse_args()

    src_bundle = Path(args.input)
    puma_res = Path(args.puma_resources)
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
    with tempfile.TemporaryDirectory(prefix="puma-dock-") as tmp:
        build_textures(puma_res, dst_bundle / "Contents" / "Resources", Path(tmp))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
