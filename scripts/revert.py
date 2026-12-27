#!/usr/bin/env python3
"""Restore pristine Jaguar system files from the deploy backups.

Run on the host; uses the same untracked scripts/vm.local / environment
configuration as scripts/deploy.py.  Restores:
  HIToolbox, Extras.rsrc, HIServices, CoreGraphics, LucidaGrande.dfont,
  the four Puma preference pane icons, the original Clock.menu bundle,
  and the original Dock.app bundle, plus the original font cache names,
  then reboots and verifies MD5s.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from deploylib import (  # noqa: E402
    CLOCK_BUNDLE,
    DOCK_BUNDLE,
    TARGETS,
    Remote,
    load_config,
    print_version_banner,
    validate_remote_config,
)


def make_revert_script(cfg: dict[str, str]) -> str:
    backup_dir = cfg.get("BACKUP_DIR", "/var/backups")
    lines = [
        "set -e",
        f"BACKUP_DIR='{backup_dir}'",
    ]
    # Verify all backups first.
    for t in TARGETS:
        lines += [
            f"B=\"$BACKUP_DIR/{t['backup']}\"",
            "[ -f \"$B\" ] || { echo 'Missing backup: '" + t["backup"] + "; exit 1; }",
            f"got=$(md5 -q \"$B\")",
            f"[ \"$got\" = '{t['orig_md5']}' ] || "
            f"{{ echo 'Backup MD5 mismatch: {t['name']}'; exit 1; }}",
        ]
    cb = CLOCK_BUNDLE
    lines += [
        f"CB=\"$BACKUP_DIR/{cb['backup']}\"",
        "[ -f \"$CB\" ] || { echo 'Missing backup: '" + cb["backup"] + "; exit 1; }",
    ]
    db = DOCK_BUNDLE
    lines += [
        f"DB=\"$BACKUP_DIR/{db['backup']}\"",
        "[ -f \"$DB\" ] || { echo 'Missing backup: '" + db["backup"] + "; exit 1; }",
    ]
    # Atomically restore targets.
    for t in TARGETS:
        lines += [
            f"T='{t['path']}'",
            f"B=\"$BACKUP_DIR/{t['backup']}\"",
            "D=$(dirname \"$T\"); N=$(basename \"$T\")",
            "TMP=\"$D/.$N.puma-revert.$$\"",
            "cp -p \"$B\" \"$TMP\"",
            "chown root:wheel \"$TMP\"",
            f"chmod {t['mode']} \"$TMP\"",
            "mv \"$TMP\" \"$T\"",
        ]
    # Restore Clock.menu from its tar backup, verifying the original files.
    lines += [
        f"CT='{cb['path']}'",
        "CD=$(dirname \"$CT\")",
        "CR=\"$CD/.Clock.menu.revert.$$\"",
        "COLD=\"$CD/.Clock.menu.puma-old.$$\"",
        "rm -rf \"$CR\" \"$COLD\"",
        "mkdir \"$CR\"",
        "tar -xf \"$CB\" -C \"$CR\"",
    ]
    for rel, expected in cb["orig_files"].items():
        lines += [
            f"got=$(md5 -q \"$CR/Clock.menu/{rel}\")",
            f"[ \"$got\" = '{expected}' ] || "
            f"{{ echo 'Clock.menu backup content mismatch: {rel}'; exit 1; }}",
        ]
    lines += [
        "chown -R root:wheel \"$CR/Clock.menu\"",
        "find \"$CR/Clock.menu\" -type d -exec chmod 755 {} \\;",
        "find \"$CR/Clock.menu\" -type f -exec chmod 644 {} \\;",
        "if [ -d \"$CT\" ]; then mv \"$CT\" \"$COLD\"; fi",
        "mv \"$CR/Clock.menu\" \"$CT\"",
        "rm -rf \"$CR\" \"$COLD\"",
    ]
    # Restore Dock.app from its tar backup, verifying the original files.
    lines += [
        f"DT='{db['path']}'",
        "DD=$(dirname \"$DT\")",
        "DR=\"$DD/.Dock.app.revert.$$\"",
        "DOLD=\"$DD/.Dock.app.puma-old.$$\"",
        "rm -rf \"$DR\" \"$DOLD\"",
        "mkdir \"$DR\"",
        "tar -xf \"$DB\" -C \"$DR\"",
    ]
    for rel, expected in db["orig_files"].items():
        lines += [
            f"got=$(md5 -q \"$DR/Dock.app/{rel}\")",
            f"[ \"$got\" = '{expected}' ] || "
            f"{{ echo 'Dock.app backup content mismatch: {rel}'; exit 1; }}",
        ]
    lines += [
        "chown -R root:wheel \"$DR/Dock.app\"",
        "find \"$DR/Dock.app\" -type d -exec chmod 755 {} \\;",
        "find \"$DR/Dock.app\" -type f -exec chmod 644 {} \\;",
        "chmod 755 \"$DR/Dock.app/Contents/MacOS/Dock\"",
        "if [ -d \"$DT\" ]; then mv \"$DT\" \"$DOLD\"; fi",
        "mv \"$DR/Dock.app\" \"$DT\"",
        "rm -rf \"$DR\" \"$DOLD\"",
    ]
    # Restore original font caches.
    for cache in (
        "/System/Library/Fonts/.coveredCharCache",
        "/System/Library/Fonts/.default.fcache",
        "/Library/Fonts/.default.fcache",
    ):
        lines += [
            f"C='{cache}'",
            "if [ -f \"$C.jagorig\" ]; then rm -f \"$C\"; mv \"$C.jagorig\" \"$C\"; fi",
        ]
    # Restore the original preference-pane cache if one was backed up.
    lines += [
        "for C in /Users/*/Library/Caches/com.apple.preferencepanes.cache "
        "/Library/Caches/com.apple.preferencepanes.cache; do",
        "  if [ -f \"$C.jagorig\" ]; then rm -f \"$C\"; mv \"$C.jagorig\" \"$C\"; fi",
        "done",
    ]
    lines += [
        "sync",
        "echo REVERT_OK",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python3 scripts/revert.py\n"
            "  python3 scripts/revert.py --no-reboot\n"
            "  python3 scripts/revert.py --config scripts/vm.local\n"
            "\n"
            "Configuration is read from scripts/vm.local and/or environment\n"
            "variables; see scripts/deploylib.py for all recognized keys.\n"
        ),
    )
    ap.add_argument(
        "--config",
        default=None,
        metavar="PATH",
        help="path to vm.local configuration (default: scripts/vm.local)",
    )
    ap.add_argument(
        "--no-reboot",
        action="store_true",
        help="restore files without rebooting or verifying post-reboot state",
    )
    args = ap.parse_args()

    print_version_banner("revert")
    cfg = load_config(args.config)
    validate_remote_config(cfg)
    remote = Remote(cfg, args.config)

    print("Restoring pristine Jaguar files from backups...")
    out = remote.sudo_sh(make_revert_script(cfg), timeout=120)
    sys.stdout.write(out.decode("utf-8", "replace"))
    if b"REVERT_OK" not in out:
        raise SystemExit("Remote revert did not report success")

    if not args.no_reboot:
        remote.reboot_and_wait()
        import time

        time.sleep(5)
        remote.verify_installed("orig")
        print("Verified restored original MD5s.")
    else:
        print("Skipping reboot; restored files activate on restart.")

    print("Revert complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
