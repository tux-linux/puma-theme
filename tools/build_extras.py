#!/usr/bin/env python3
r"""Build a Jaguar (10.2) Extras.rsrc with Puma (10.1) artwork.

The first pass transplants every Puma pxm# resource whose canvas geometry
matches Jaguar's slot.  Slots that share a canvas but have more states in
Jaguar reuse the Puma frames; slots whose canvas dimensions changed are
reported and left untouched (they need an explicit crop/remap).

Usage:
  python3 tools/build_extras.py --puma PUMA.rsrc --jaguar JAGUAR.rsrc \
      --out Extras.rsrc [--report report.txt]
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import pxm  # noqa: E402
from rsrc import Rsrc  # noqa: E402

PXM = b"pxm#"


def build(puma_path: str, jaguar_path: str, out_path: str):
    puma = Rsrc.load(puma_path)
    jag = Rsrc.load(jaguar_path)
    before = Rsrc.load(jaguar_path)

    direct = []
    transplanted = []
    geometry_skipped = []
    missing = []

    for ref in puma.refs.get(PXM, []):
        rid = ref.id
        target = jag.find(PXM, rid)
        if target is None:
            missing.append(rid)
            continue
        hs = pxm.header(ref.data)
        hb = pxm.header(target.data)
        if (hs["w"], hs["h"]) == (hb["w"], hb["h"]):
            if hs["count"] == hb["count"]:
                data = ref.data
                direct.append(rid)
            else:
                data = pxm.transplant(target.data, ref.data)
                transplanted.append((rid, hs["count"], hb["count"]))
            jag.set_data(PXM, rid, data)
        else:
            geometry_skipped.append(
                (rid, puma.name_of(ref), f"{hs['w']}x{hs['h']}x{hs['count']}",
                 f"{hb['w']}x{hb['h']}x{hb['count']}")
            )

    # Verify nothing outside pxm# changed.
    for rtype in before.types:
        if rtype == PXM:
            continue
        for ref in before.refs[rtype]:
            other = jag.find(rtype, ref.id)
            if other is None or other.data != ref.data:
                raise SystemExit(f"unexpected change in {rtype!r} {ref.id}")

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "wb") as fh:
        fh.write(jag.to_bytes())

    jag_only = sorted(set(jag.ids(PXM)) - set(puma.ids(PXM)))
    report = []
    report.append(f"Puma source: {puma_path}")
    report.append(f"Jaguar base: {jaguar_path}")
    report.append(f"Output:      {out_path} ({os.path.getsize(out_path)} bytes)")
    report.append(f"pxm# copied directly (same w/h/count): {len(direct)}")
    report.append(f"pxm# transplanted (same w/h, extra Jag states): {len(transplanted)}")
    for rid, pc, jc in transplanted:
        report.append(f"  {rid}: Puma {pc} states -> Jaguar {jc} states")
    report.append(f"pxm# geometry mismatches left as Jaguar: {len(geometry_skipped)}")
    for rid, name, ps, js in geometry_skipped:
        report.append(f"  {rid} {name}: Puma {ps} vs Jaguar {js}")
    report.append(f"pxm# present only in Puma: {len(missing)}")
    report.append(f"pxm# present only in Jaguar: {len(jag_only)} (kept as Jaguar)")
    text = "\n".join(report)
    print(text)
    return text


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Checks that every non-pxm# resource in the Jaguar input is left\n"
            "byte-identical and verifies known Puma/Jaguar resource overlaps.\n"
        ),
    )
    ap.add_argument(
        "--puma",
        required=True,
        metavar="PATH",
        help="pristine Puma 10.1 Extras.rsrc (artwork source)",
    )
    ap.add_argument(
        "--jaguar",
        required=True,
        metavar="PATH",
        help="pristine Jaguar 10.2 Extras.rsrc (base resource file)",
    )
    ap.add_argument(
        "--out",
        required=True,
        metavar="PATH",
        help="output path for the merged Jaguar-compatible Extras.rsrc",
    )
    ap.add_argument(
        "--report",
        metavar="PATH",
        help="optional path to write the merge report",
    )
    args = ap.parse_args()
    text = build(args.puma, args.jaguar, args.out)
    if args.report:
        with open(args.report, "w") as fh:
            fh.write(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
