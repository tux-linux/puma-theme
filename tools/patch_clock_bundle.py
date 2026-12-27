#!/usr/bin/env python3
r"""Prepare Puma's 10.1 Clock.menu bundle for use on Jaguar.

Puma's Clock.menu contains its own MBCView and AppleClockExtra classes.  Jaguar's
SystemUIServer and SystemUIPlugin already define classes with those names, and
Jaguar's menu-extra loader refuses unknown NSPrincipalClass values.  Since a
bundle class cannot replace an already loaded class, rename the Puma classes to
non-conflicting names; use one of Jaguar's whitelisted (but unused) extra names
for the principal class so SystemUIServer loads the Puma implementation.

The actual rendering code, resources and shadow style come from Puma's Clock
binary/resources unchanged apart from these class-name compatibility edits.

Usage:
  python3 tools/patch_clock_bundle.py --input PUMA/Clock.menu \
      --output build/stage/ClockMenu

The output path is the staged bundle root (contents of Clock.menu), ready for
scripts/deploy.py to install as /System/Library/CoreServices/Menu Extras/Clock.menu.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
from pathlib import Path

PUMA_CLOCK_MD5 = "2ac428a24cce2692e297711210456467"
FINAL_BINARY_MD5 = "6e892ed59ec7b24f9a38afa87392d60f"
FINAL_INFO_MD5 = "9ee8e535dd64aab26967072bc018eaa6"

# Puma class name -> compatible replacement of no greater length.
CLASS_RENAMES = {
    b"MBCView\x00": b"PBCView\x00",
    b"AppleClockExtra\x00": b"WorkspaceMenu\x00\x00\x00",
}
PRINCIPAL_CLASS = "WorkspaceMenu"


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def patch_binary(data: bytes) -> bytes:
    if md5_bytes(data) != PUMA_CLOCK_MD5:
        raise SystemExit(
            "Unexpected Puma Clock binary MD5 "
            f"{md5_bytes(data)} (expected {PUMA_CLOCK_MD5})"
        )
    out = bytearray(data)
    for old, new in CLASS_RENAMES.items():
        if len(new) > len(old):
            raise SystemExit("Replacement class name is too long")
        if old == b"AppleClockExtra\x00":
            # The class names are adjacent in __TEXT; keep the full slot width.
            old_slot = old
            matches = []
            pos = 0
            while True:
                idx = bytes(out).find(old_slot, pos)
                if idx < 0:
                    break
                matches.append(idx)
                pos = idx + 1
            # The class metadata name pointer targets the definition in the
            # class-name block (preceded by NSMenuExtra/"Style" strings).
            expected = 0x4A94
            if expected not in matches:
                raise SystemExit("Puma Clock AppleClockExtra name slot not found")
            out[expected : expected + len(old_slot)] = new.ljust(len(old_slot), b"\x00")
        else:
            idx = bytes(out).find(old)
            if idx < 0:
                raise SystemExit(f"Puma Clock name {old!r} not found")
            if idx != 0x3CC0:
                raise SystemExit(f"Unexpected MBCView name slot offset {idx:#x}")
            out[idx : idx + len(old)] = new
    if md5_bytes(bytes(out)) != FINAL_BINARY_MD5:
        raise SystemExit(
            "Patched Clock binary MD5 "
            f"{md5_bytes(bytes(out))} (expected {FINAL_BINARY_MD5})"
        )
    return bytes(out)


def patch_info_plist(data: bytes) -> bytes:
    old = b"<string>ClockExtra</string>"
    new = f"<string>{PRINCIPAL_CLASS}</string>".encode()
    if old not in data:
        raise SystemExit("Puma Clock Info.plist NSPrincipalClass entry not found")
    out = data.replace(old, new, 1)
    if md5_bytes(out) != FINAL_INFO_MD5:
        raise SystemExit(
            "Patched Clock Info.plist MD5 "
            f"{md5_bytes(out)} (expected {FINAL_INFO_MD5})"
        )
    return out


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "--input",
        required=True,
        metavar="PATH",
        help="Puma 10.1 Clock.menu bundle directory",
    )
    ap.add_argument(
        "--output",
        required=True,
        metavar="PATH",
        help="output staged bundle directory (copied contents of Clock.menu)",
    )
    args = ap.parse_args()

    src = Path(args.input)
    dst = Path(args.output)
    binary = src / "Contents" / "MacOS" / "Clock"
    info = src / "Contents" / "Info.plist"
    if not binary.is_file():
        raise SystemExit(f"Missing Puma Clock executable: {binary}")
    if not info.is_file():
        raise SystemExit(f"Missing Puma Clock Info.plist: {info}")

    if dst.exists():
        shutil.rmtree(dst)
    # Copy the bundle contents (not the outer .menu directory) so dst itself is
    # the staged bundle directory.
    shutil.copytree(src / "Contents", dst / "Contents")
    # Drop macOS metadata files that may appear when extracting an archive.
    for p in list((dst / "Contents").rglob("*")):
        if p.name.startswith("._") or p.name == "PaxHeader":
            if p.is_dir():
                shutil.rmtree(p)
            else:
                p.unlink()

    out_bin = dst / "Contents" / "MacOS" / "Clock"
    out_bin.write_bytes(patch_binary(out_bin.read_bytes()))
    out_bin.chmod(0o755)
    out_info = dst / "Contents" / "Info.plist"
    out_info.write_bytes(patch_info_plist(out_info.read_bytes()))
    out_info.chmod(0o644)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
