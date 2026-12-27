#!/usr/bin/env python3
r"""Restore Puma's text-shadow style table in Jaguar 10.2 HIServices.

Jaguar's HIServices has the same CoreAppearance font-style table that the
earlier Tiger work patched, but with a compact 16-byte record layout:

    struct StyleRecord {
        int16_t  outsets[4];   // top, left, bottom, right
        uint32_t styleString;  // pointer to a CoreGraphics style descriptor
        uint32_t mask;
    };

The font-to-record mapping table itself is identical in spirit to Puma's:
font ids 100 (menu title), 104 (window title) and 105 (push button) are
mapped to records 1, 3 and 4.  Jaguar zeroed records 1..4, while Puma filled
them with soft gray drop shadows:

    record 1: outsets (1, 2, 4, 2), style Ka = 0.85
    record 2: outsets (1, 2, 4, 2), style Ka = 0.7
    record 3: outsets (1, 2, 3, 2), style Ka = 0.85
    record 4: outsets (1, 2, 4, 2), style Ka = 0.6

Jaguar already contains the same CoreGraphics style descriptor strings, so
the patch reuses those native strings and only copies Puma's outsets, masks,
and pointers to Jaguar's equivalent strings.

Usage (offline on a copy of Jaguar's HIServices):

    python3 tools/patch_text_shadows.py \
        --input HIServices-jaguar --output HIServices-patched

The input is expected to be the unpatched 10.2 HIServices binary
(MD5 4ff351686ba5370626a32d45c54e1b31).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import struct

# File offsets in Jaguar 10.2 (6C115) HIServices.
TABLE_OFF = 0x46114  # style-record table, 16 bytes per record
REC_SIZE = 16

# Descriptor strings already present in Jaguar's HIServices __TEXT.
STYLE_STRINGS = {
    0.85: 0x9303F2F4,
    0.7: 0x9303F33C,
    0.6: 0x9303F380,
}

EXPECTED_MD5 = "4ff351686ba5370626a32d45c54e1b31"

# (record index, outsets, style Ka, mask)
PUMA_RECORDS = [
    (1, (1, 2, 4, 2), 0.85, 0x5),
    (2, (1, 2, 4, 2), 0.7, 0x5),
    (3, (1, 2, 3, 2), 0.85, 0x7),
    (4, (1, 2, 4, 2), 0.6, 0x5),
]


def patch(data: bytes) -> bytes:
    if hashlib.md5(data).hexdigest() != EXPECTED_MD5:
        raise SystemExit(
            "Input is not the expected Jaguar 10.2 HIServices binary "
            f"(MD5 {hashlib.md5(data).hexdigest()}, expected {EXPECTED_MD5})"
        )

    out = bytearray(data)

    # Validate the descriptor strings before referencing them.
    for ka, addr in STYLE_STRINGS.items():
        off = addr - 0x93000000
        end = data.find(b"\x00", off)
        s = data[off:end]
        expected = (b"{ Style = Shadow; Height = 2; Radius = 2; "
                    b"Azimuth = 90; Ka = " + str(ka).encode() + b"; }")
        if s != expected:
            raise SystemExit(f"Unexpected style string at {addr:#x}: {s!r}")

    # Jaguar records 1..4 must be empty in the unpatched binary.
    for idx, _outsets, _ka, _mask in PUMA_RECORDS:
        off = TABLE_OFF + idx * REC_SIZE
        if data[off:off + REC_SIZE] != b"\x00" * REC_SIZE:
            raise SystemExit(f"Record {idx} at {off:#x} is not zero; already patched?")

    # Preserve Jaguar's own records 0, 5, 6 untouched.
    for idx, outsets, ka, mask in PUMA_RECORDS:
        off = TABLE_OFF + idx * REC_SIZE
        rec = struct.pack(">4hII", *outsets, STYLE_STRINGS[ka], mask)
        out[off:off + REC_SIZE] = rec

    return bytes(out)


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "--input",
        required=True,
        metavar="PATH",
        help="pristine Jaguar 10.2 HIServices binary (MD5 4ff351686ba5370626a32d45c54e1b31)",
    )
    ap.add_argument(
        "--output",
        required=True,
        metavar="PATH",
        help="output path for the shadow-patched HIServices binary",
    )
    args = ap.parse_args()

    with open(args.input, "rb") as fh:
        data = fh.read()

    patched = patch(data)
    with open(args.output, "wb") as fh:
        fh.write(patched)

    print(f"Wrote {args.output} ({len(patched)} bytes)")
    print(f"MD5 {hashlib.md5(patched).hexdigest()}")
    for idx, outsets, ka, mask in PUMA_RECORDS:
        off = TABLE_OFF + idx * REC_SIZE
        print(f"  record {idx} @ {off:#x}: outsets={outsets} Ka={ka} mask={mask:#x}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
