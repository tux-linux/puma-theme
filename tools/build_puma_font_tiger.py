#!/usr/bin/env python3
r"""Build a Tiger-compatible Lucida Grande dfont from Puma's 10.1 dfont.

Puma's 10.1 LucidaGrande.dfont is not accepted by Tiger 10.4's ATS font
engine: its sfnt resources have no ``OS/2`` or ``gasp`` tables, so ATS reports
0 glyphs and CoreGraphics falls back to Helvetica.  Tiger's original
LucidaGrande.dfont has those tables.

This tool extracts Puma's regular and bold sfnt resources, injects the
``OS/2`` and ``gasp`` tables from Tiger's original LucidaGrande.dfont into
each sfnt, and writes a replacement dfont that retains Puma's glyph outlines,
hinting, metrics, FOND resources and AAT tables.  It uses only the Python
standard library.

Usage:
  python3 tools/build_puma_font_tiger.py \
      --puma work/puma/LucidaGrande.dfont \
      --tiger work/tiger-original/LucidaGrande.dfont \
      --out build/stage/LucidaGrande
"""
from __future__ import annotations

import argparse
import hashlib
import os
import struct
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from rsrc import Rsrc  # noqa: E402

PUMA_FONT_MD5 = "366abb052da001070e6c190d88c1aa77"
TIGER_FONT_MD5 = "ee6435fafa0704c641292ead5007b619"
FINAL_FONT_MD5 = "3e08d1a34a58508f1e13d2a1986a7578"


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def parse_dfont(path: Path):
    """Return resource bodies by type/id from a classic Mac dfont."""
    data = path.read_bytes()
    if len(data) < 16:
        raise SystemExit(f"Not a dfont file: {path}")
    dataoff, mapoff, datalen, maplen = struct.unpack_from(">IIII", data, 0)
    if mapoff + 28 > len(data):
        raise SystemExit(f"Invalid dfont map offset in {path}")
    typeoff, _nameoff = struct.unpack_from(">HH", data, mapoff + 24)
    toff = mapoff + typeoff
    ntypes = struct.unpack_from(">H", data, toff)[0] + 1
    p = toff + 2
    resources = []
    for _ in range(ntypes):
        rtype = data[p : p + 4]
        count = struct.unpack_from(">H", data, p + 4)[0] + 1
        refoff = struct.unpack_from(">H", data, p + 6)[0]
        rp = toff + refoff
        for _ in range(count):
            rid, _noff, attrdoff, _handle = struct.unpack_from(">hHII", data, rp)
            rp += 12
            doff = attrdoff & 0xFFFFFF
            size = struct.unpack_from(">I", data, dataoff + doff)[0]
            body = data[dataoff + doff + 4 : dataoff + doff + 4 + size]
            resources.append((rtype, rid, body))
        p += 8
    return resources


def sfnt_tables(body: bytes):
    if len(body) < 12:
        raise SystemExit("sfnt resource too short")
    version, num_tables = struct.unpack_from(">IH", body, 0)
    if version != 0x00010000:
        raise SystemExit(f"Unsupported sfnt version {version:#x}")
    tables = {}
    for i in range(num_tables):
        off = 12 + i * 16
        tag, _checksum, toff, tlen = struct.unpack_from(">4sIII", body, off)
        tables[tag] = body[toff : toff + tlen]
    return tables


def sfnt_style(body: bytes) -> str:
    """Classify an sfnt resource as 'regular' or 'bold' via head.macStyle."""
    tables = sfnt_tables(body)
    head = tables.get(b"head")
    if not head or len(head) < 46:
        raise SystemExit("sfnt missing head table")
    mac_style = struct.unpack_from(">H", head, 44)[0]
    return "bold" if (mac_style & 1) else "regular"


def table_checksum(data: bytes) -> int:
    padded = bytes(data) + b"\0" * ((4 - len(data) % 4) % 4)
    total = 0
    for (word,) in struct.iter_unpack(">I", padded):
        total = (total + word) & 0xFFFFFFFF
    return total


def build_sfnt(tables: dict[bytes, bytes]) -> bytes:
    tags = sorted(tables)
    n = len(tags)
    power = 1
    selector = 0
    while power * 2 <= n:
        power *= 2
        selector += 1
    search_range = power * 16
    range_shift = n * 16 - search_range

    work = {tag: bytearray(data) for tag, data in tables.items()}
    if b"head" in work and len(work[b"head"]) >= 12:
        work[b"head"][8:12] = b"\0\0\0\0"

    header = struct.pack(">IHHHH", 0x00010000, n, search_range, selector, range_shift)
    offset = 12 + 16 * n
    records = []
    body_parts = []
    head_file_offset = None
    for tag in tags:
        data = bytes(work[tag])
        checksum = table_checksum(data)
        records.append(struct.pack(">4sIII", tag, checksum, offset, len(data)))
        if tag == b"head":
            head_file_offset = offset
        pad = b"\0" * ((4 - len(data) % 4) % 4)
        body_parts.append(data + pad)
        offset += len(data) + len(pad)

    out = bytearray(header + b"".join(records) + b"".join(body_parts))
    if head_file_offset is not None:
        total = table_checksum(bytes(out))
        adjustment = (0xB1B0AFBA - total) & 0xFFFFFFFF
        struct.pack_into(">I", out, head_file_offset + 8, adjustment)
    return bytes(out)


def build(puma_path: Path, tiger_path: Path, out_path: Path) -> bytes:
    if md5_bytes(puma_path.read_bytes()) != PUMA_FONT_MD5:
        raise SystemExit(f"Unexpected Puma LucidaGrande.dfont MD5: {puma_path}")
    if md5_bytes(tiger_path.read_bytes()) != TIGER_FONT_MD5:
        raise SystemExit(f"Unexpected Tiger LucidaGrande.dfont MD5: {tiger_path}")

    puma_res = parse_dfont(puma_path)
    tiger_res = parse_dfont(tiger_path)
    puma_fonts = {}
    for rtype, rid, body in puma_res:
        if rtype == b"sfnt":
            puma_fonts[sfnt_style(body)] = (rid, body)
    tiger_extra = {}
    for rtype, _rid, body in tiger_res:
        if rtype == b"sfnt":
            style = sfnt_style(body)
            tables = sfnt_tables(body)
            tiger_extra[style] = {
                b"OS/2": tables[b"OS/2"],
                b"gasp": tables[b"gasp"],
            }
    missing = [s for s in ("regular", "bold") if s not in puma_fonts]
    if missing:
        raise SystemExit(f"Puma dfont missing styles: {missing}")

    rsrc = Rsrc.load(str(puma_path))
    for style in ("regular", "bold"):
        rid, body = puma_fonts[style]
        tables = sfnt_tables(body)
        for tag, data in tiger_extra[style].items():
            tables.setdefault(tag, data)
        rsrc.set_data(b"sfnt", rid, build_sfnt(tables))
    out = rsrc.to_bytes()
    got = md5_bytes(out)
    if got != FINAL_FONT_MD5:
        raise SystemExit(
            f"Built Tiger LucidaGrande.dfont MD5 {got} (expected {FINAL_FONT_MD5})"
        )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(out)
    print(f"Wrote {out_path} ({len(out)} bytes, MD5 {got})")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "--puma",
        required=True,
        metavar="PATH",
        help="Puma 10.1 LucidaGrande.dfont",
    )
    ap.add_argument(
        "--tiger",
        required=True,
        metavar="PATH",
        help="pristine Tiger 10.4.11 LucidaGrande.dfont (OS/2/gasp template)",
    )
    ap.add_argument(
        "--out",
        required=True,
        metavar="PATH",
        help="output path for the Tiger-compatible dfont",
    )
    args = ap.parse_args()
    build(Path(args.puma), Path(args.tiger), Path(args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
