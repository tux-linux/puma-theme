#!/usr/bin/env python3
"""Fetch Puma 10.1 resources needed by the theme tools from a Puma VM.

Usage:
  python3 scripts/fetch_puma.py <puma-ip> <ssh-password> [options]

Examples:
  python3 scripts/fetch_puma.py user@192.168.64.2 password
  python3 scripts/fetch_puma.py user@192.168.64.2 -

The fetched assets are stored in the ignored local directory work/puma/ by
default.  Nothing is committed to git and no environment variables are needed.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import io
import os
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from deploylib import (  # noqa: E402
    PUMA_CLOCK_MD5,
    PUMA_DOCK_PDF_MD5,
    PUMA_EXTRAS_MD5,
    PUMA_FINDER_COMPUTER_MD5,
    PUMA_FINDER_ICON_MD5,
    PUMA_FIND_ICON_MD5,
    PUMA_FINDER_LOCALIZED_MD5,
    PUMA_HOME_ICNS_MD5,
    PUMA_FINDER_TOOLBAR_MD5,
    PUMA_FONT_MD5,
    PUMA_PREF_ICON_MD5,
    SSHClient,
    md5_bytes,
    md5_file,
)

REMOTE_EXTRAS = "System/Library/Frameworks/Carbon.framework/Versions/A/Frameworks/HIToolbox.framework/Versions/A/Resources/Extras.rsrc"
REMOTE_FONT = "System/Library/Fonts/LucidaGrande.dfont"
REMOTE_CLOCK = "System/Library/CoreServices/Menu Extras/Clock.menu"
REMOTE_DOCK_RES = "System/Library/CoreServices/Dock.app/Contents/Resources"
REMOTE_PREF_PANES = "System/Library/PreferencePanes"
REMOTE_FINDER_RES = "System/Library/CoreServices/Finder.app/Contents/Resources"

PREF_ICON_RELS = [
    "DesktopPictures.prefPane/Contents/Resources/DesktopPictures.tiff",
    "Keyboard.prefPane/Contents/Resources/Keyboard.tiff",
    "Mouse.prefPane/Contents/Resources/Mouse.tiff",
    "UniversalAccessPref.prefPane/Contents/Resources/UniversalAccessPref.tiff",
]

REMOTE_PATHS = [
    REMOTE_EXTRAS,
    REMOTE_FONT,
    REMOTE_CLOCK,
    f"{REMOTE_DOCK_RES}/left.pdf",
    f"{REMOTE_DOCK_RES}/middle.pdf",
    f"{REMOTE_DOCK_RES}/right.pdf",
    f"{REMOTE_FINDER_RES}/English.lproj/Localized.rsrc",
    f"{REMOTE_FINDER_RES}/toolbar.plist",
    f"{REMOTE_FINDER_RES}/computer.icns",
    f"{REMOTE_FINDER_RES}/Finder.icns",
    f"{REMOTE_FINDER_RES}/find.icns",
    f"{REMOTE_FINDER_RES}/home.icns",
    *[f"{REMOTE_PREF_PANES}/{rel}" for rel in PREF_ICON_RELS],
]


def write_file(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def fetch(host: str, password: str, user: str, port: str, output: Path) -> None:
    ssh = SSHClient(host, user, password, port)
    quoted = " ".join(
        "'" + p.replace("'", "'\\''") + "'" for p in REMOTE_PATHS
    )
    print(f"Fetching Puma resources from {user}@{host}...")
    tar_bytes = ssh.check(
        f"tar -czf - -C / {quoted}", timeout=120
    )

    members = {}
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz") as tf:
        for member in tf.getmembers():
            name = member.name.lstrip("./")
            if member.isdir():
                continue
            if not member.isfile():
                continue
            fh = tf.extractfile(member)
            if fh is None:
                continue
            members[name] = fh.read()

    missing = [
        p for p in REMOTE_PATHS if p != REMOTE_CLOCK and p not in members
    ]
    if missing:
        raise SystemExit(
            "Puma tar stream is missing expected paths:\n  " + "\n  ".join(missing)
        )

    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".puma-fetch-", dir=str(output.parent)))
    try:
        write_file(tmp / "Extras.rsrc", members[REMOTE_EXTRAS])
        write_file(tmp / "LucidaGrande.dfont", members[REMOTE_FONT])

        clock_prefix = REMOTE_CLOCK + "/"
        clock_count = 0
        for name, data in members.items():
            if name.startswith(clock_prefix):
                rel = name[len(clock_prefix) :]
                if not rel:
                    continue
                out = tmp / "Clock.menu" / rel
                write_file(out, data)
                clock_count += 1
        if clock_count == 0:
            raise SystemExit("No Clock.menu files found in Puma tar stream")

        for pdf in ("left.pdf", "middle.pdf", "right.pdf"):
            write_file(
                tmp / "DockResources" / pdf,
                members[f"{REMOTE_DOCK_RES}/{pdf}"],
            )
        write_file(
            tmp / "FinderLocalized.rsrc",
            members[f"{REMOTE_FINDER_RES}/English.lproj/Localized.rsrc"],
        )
        write_file(
            tmp / "FinderToolbar.plist",
            members[f"{REMOTE_FINDER_RES}/toolbar.plist"],
        )
        write_file(
            tmp / "FinderComputer.icns",
            members[f"{REMOTE_FINDER_RES}/computer.icns"],
        )
        write_file(
            tmp / "Finder.icns",
            members[f"{REMOTE_FINDER_RES}/Finder.icns"],
        )
        write_file(
            tmp / "find.icns",
            members[f"{REMOTE_FINDER_RES}/find.icns"],
        )
        write_file(
            tmp / "home.icns",
            members[f"{REMOTE_FINDER_RES}/home.icns"],
        )
        for rel in PREF_ICON_RELS:
            write_file(
                tmp / "PreferencePanes" / rel,
                members[f"{REMOTE_PREF_PANES}/{rel}"],
            )

        # Verify hashes before replacing the destination.
        checks = [
            (tmp / "Extras.rsrc", PUMA_EXTRAS_MD5, "Puma Extras.rsrc"),
            (tmp / "LucidaGrande.dfont", PUMA_FONT_MD5, "Puma LucidaGrande.dfont"),
            (
                tmp / "Clock.menu" / "Contents" / "MacOS" / "Clock",
                PUMA_CLOCK_MD5,
                "Puma Clock binary",
            ),
        ]
        for pdf, expected in PUMA_DOCK_PDF_MD5.items():
            checks.append((tmp / "DockResources" / pdf, expected, f"Puma {pdf}"))
        for rel, expected in PUMA_PREF_ICON_MD5.items():
            checks.append(
                (tmp / "PreferencePanes" / rel, expected, f"Puma {rel}")
            )
        checks += [
            (
                tmp / "FinderLocalized.rsrc",
                PUMA_FINDER_LOCALIZED_MD5,
                "Puma Finder Localized.rsrc",
            ),
            (
                tmp / "FinderToolbar.plist",
                PUMA_FINDER_TOOLBAR_MD5,
                "Puma Finder toolbar.plist",
            ),
            (
                tmp / "FinderComputer.icns",
                PUMA_FINDER_COMPUTER_MD5,
                "Puma Finder computer.icns",
            ),
            (
                tmp / "Finder.icns",
                PUMA_FINDER_ICON_MD5,
                "Puma Finder.icns",
            ),
            (
                tmp / "find.icns",
                PUMA_FIND_ICON_MD5,
                "Puma find.icns",
            ),
            (
                tmp / "home.icns",
                PUMA_HOME_ICNS_MD5,
                "Puma home.icns",
            ),
        ]
        for path, expected, label in checks:
            if not path.is_file():
                raise SystemExit(f"Missing fetched asset: {label} ({path})")
            got = md5_file(path)
            if got != expected:
                raise SystemExit(
                    f"Unexpected {label} MD5 {got} (expected {expected})"
                )

        old = output.with_name(output.name + ".old")
        if old.exists():
            shutil.rmtree(old)
        if output.exists():
            output.rename(old)
        tmp.rename(output)
        if old.exists():
            shutil.rmtree(old)
        print(f"Fetched assets into {output}")
        print(f"  Extras.rsrc: {PUMA_EXTRAS_MD5}")
        print(f"  LucidaGrande.dfont: {PUMA_FONT_MD5}")
        print(f"  Clock.menu files: {clock_count}")
        print(f"  Dock PDF patterns: {len(PUMA_DOCK_PDF_MD5)}")
        print(f"  Preference icons: {len(PREF_ICON_RELS)}")
        print("  Finder resources: Localized.rsrc, toolbar.plist, computer.icns")
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python3 scripts/fetch_puma.py user@192.168.64.2 password\n"
            "  python3 scripts/fetch_puma.py user@192.168.64.2 -\n"
        ),
    )
    ap.add_argument("host", help="Puma VM [user@]IP address or hostname")
    ap.add_argument(
        "password",
        help="SSH password for the Puma VM ('-' prompts securely)",
    )
    ap.add_argument(
        "--user",
        default=None,
        help="SSH username on Puma VM (or include user@ in host)",
    )
    ap.add_argument(
        "--port",
        default="22",
        help="SSH port on Puma VM (default: 22)",
    )
    ap.add_argument(
        "--output",
        default=str(ROOT / "work" / "puma"),
        metavar="DIR",
        help="local output directory (default: work/puma)",
    )
    args = ap.parse_args()
    password = args.password
    if password == "-":
        password = getpass.getpass("SSH password: ")
    fetch(args.host, password, args.user or "", args.port, Path(args.output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
