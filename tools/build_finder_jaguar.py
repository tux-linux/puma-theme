#!/usr/bin/env python3
r"""Bring Jaguar's Finder toolbar closer to Puma 10.1.

Jaguar's Finder uses a rewritten toolbar:
  * Puma's Back button PICTs (Localized.rsrc 7600,7601,7602,7605-7609)
    differ from Jaguar's updated arrow art (which also added Forward PICTs
    7610-7618);
  * Puma's toolbar.plist has only the classic default items (BACK, SWCH,
    separator, COMP, HOME, FAVS, APPS) and no Forward/Search items;
  * Jaguar's Computer system icon lives in SystemIcons.bundle as iMac.icns
    (blue-screen monitor); Puma Finder used computer.icns (black monitor).

This tool copies Puma's arrow PICT data into Jaguar's Localized.rsrc, uses
Puma's toolbar.plist, and uses Puma's computer.icns as iMac.icns.  All inputs
are verified by MD5 first.

Usage:
  python3 tools/build_finder_jaguar.py \
      --jaguar-localized JAG/English.lproj/Localized.rsrc \
      --jaguar-toolbar JAG/toolbar.plist \
      --puma-localized PUMA/English.lproj/Localized.rsrc \
      --puma-toolbar PUMA/toolbar.plist \
      --puma-computer-icon PUMA/computer.icns \
      --out-localized OUT/Localized.rsrc \
      --out-toolbar OUT/toolbar.plist \
      --out-computer-icon OUT/iMac.icns
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from rsrc import Rsrc  # noqa: E402

JAG_LOCALIZED_MD5 = "ef3354202613ea9689394b993a3e3c01"
JAG_TOOLBAR_MD5 = "d38e5d55142f4ae733d46120e69dd7db"
PUMA_LOCALIZED_MD5 = "669a537255bb1c1163af63adbaadf29a"
PUMA_TOOLBAR_MD5 = "61daa0292eff808290c5a9b97ce94773"
PUMA_COMPUTER_MD5 = "c577409f649da80d41b31dcd74d8fa69"

FINAL_LOCALIZED_MD5 = "fa7e84955723e2083d5d44f9353ee477"
FINAL_TOOLBAR_MD5 = "61daa0292eff808290c5a9b97ce94773"
FINAL_COMPUTER_MD5 = "c577409f649da80d41b31dcd74d8fa69"

BACK_ARROW_PICTS = [7600, 7601, 7602, 7605, 7606, 7607, 7608, 7609]


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def check_file(path: Path, expected: str, label: str) -> bytes:
    data = path.read_bytes()
    got = md5_bytes(data)
    if got != expected:
        raise SystemExit(
            f"Unexpected {label} MD5 {got} (expected {expected}): {path}"
        )
    return data


def build(
    jag_localized: Path,
    jag_toolbar: Path,
    puma_localized: Path,
    puma_toolbar: Path,
    puma_computer: Path,
    out_localized: Path,
    out_toolbar: Path,
    out_computer: Path,
) -> None:
    check_file(jag_localized, JAG_LOCALIZED_MD5, "Jaguar Finder Localized.rsrc")
    check_file(jag_toolbar, JAG_TOOLBAR_MD5, "Jaguar Finder toolbar.plist")
    check_file(puma_localized, PUMA_LOCALIZED_MD5, "Puma Finder Localized.rsrc")
    puma_toolbar_data = check_file(
        puma_toolbar, PUMA_TOOLBAR_MD5, "Puma Finder toolbar.plist"
    )
    puma_computer_data = check_file(
        puma_computer, PUMA_COMPUTER_MD5, "Puma Finder computer.icns"
    )

    jag = Rsrc.load(str(jag_localized))
    puma = Rsrc.load(str(puma_localized))
    for rid in BACK_ARROW_PICTS:
        jag.set_data(b"PICT", rid, puma.get_data(b"PICT", rid))
    localized_data = jag.to_bytes()
    if md5_bytes(localized_data) != FINAL_LOCALIZED_MD5:
        raise SystemExit(
            f"Built Localized.rsrc MD5 {md5_bytes(localized_data)} "
            f"(expected {FINAL_LOCALIZED_MD5})"
        )

    for path, data, expected, label in (
        (out_localized, localized_data, FINAL_LOCALIZED_MD5, "Localized.rsrc"),
        (out_toolbar, puma_toolbar_data, FINAL_TOOLBAR_MD5, "toolbar.plist"),
        (out_computer, puma_computer_data, FINAL_COMPUTER_MD5, "iMac.icns"),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        print(f"Wrote {path} ({len(data)} bytes, MD5 {md5_bytes(data)} {label})")


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--jaguar-localized", required=True, metavar="PATH")
    ap.add_argument("--jaguar-toolbar", required=True, metavar="PATH")
    ap.add_argument("--puma-localized", required=True, metavar="PATH")
    ap.add_argument("--puma-toolbar", required=True, metavar="PATH")
    ap.add_argument("--puma-computer-icon", required=True, metavar="PATH")
    ap.add_argument("--out-localized", required=True, metavar="PATH")
    ap.add_argument("--out-toolbar", required=True, metavar="PATH")
    ap.add_argument("--out-computer-icon", required=True, metavar="PATH")
    args = ap.parse_args()
    build(
        Path(args.jaguar_localized),
        Path(args.jaguar_toolbar),
        Path(args.puma_localized),
        Path(args.puma_toolbar),
        Path(args.puma_computer_icon),
        Path(args.out_localized),
        Path(args.out_toolbar),
        Path(args.out_computer_icon),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
