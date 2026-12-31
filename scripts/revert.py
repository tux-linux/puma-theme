#!/usr/bin/env python3
"""Restore pristine Jaguar or Tiger files from deploy backups.

Usage:
  python3 scripts/revert.py <target> <host-or-ip> <ssh-password> [options]

Examples:
  python3 scripts/revert.py jaguar user@192.168.64.3 password
  python3 scripts/revert.py tiger user@192.168.64.4 password
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from deploylib import (  # noqa: E402
    apply_tiger_variant,
    DYLD_PRECACHE_LINES,
    Remote,
    SPOTLIGHT_DISABLE_LINES,
    get_profile,
    load_config,
    split_user_host,
    post_boot_health_check,
    print_version_banner,
    reenable_spotlight,
    validate_remote_config,
)


def make_revert_script(cfg: dict[str, str]) -> str:
    profile = get_profile(cfg)
    backup_dir = cfg.get("BACKUP_DIR", "/var/backups")
    lines = [
        "set -e",
        f"BACKUP_DIR='{backup_dir}'",
    ]
    # Pause Spotlight indexing before touching any files (see deploylib
    # first-boot storm note); re-enabled after post-boot verification.
    lines += SPOTLIGHT_DISABLE_LINES
    # Verify all backups first.
    for t in profile["targets"]:
        lines += [
            f"B=\"$BACKUP_DIR/{t['backup']}\"",
            "[ -f \"$B\" ] || { echo 'Missing backup: '" + t["backup"] + "; exit 1; }",
            "got=$(md5 -q \"$B\")",
            f"[ \"$got\" = '{t['orig_md5']}' ] || "
            f"{{ echo 'Backup MD5 mismatch: {t['name']}'; exit 1; }}",
        ]
    for bundle in profile.get("bundles", []):
        lines += [
            f"BB=\"$BACKUP_DIR/{bundle['backup']}\"",
            "[ -f \"$BB\" ] || { echo 'Missing backup: '" + bundle["backup"] + "; exit 1; }",
        ]
    # Atomically restore individual files.
    for t in profile["targets"]:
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
        if t.get("key") == "LucidaGrande":
            # ATS caches are intentionally left in place (see note below);
            # bump the restored font's mtime so ATS notices the swap.
            lines.append("touch \"$T\"")
    # Restore bundle directories from their tar backups.
    for bundle in profile.get("bundles", []):
        name = bundle["name"]
        executable = bundle.get("executable", "")
        key = bundle["key"]
        lines += [
            f"BB=\"$BACKUP_DIR/{bundle['backup']}\"",
            f"BT='{bundle['path']}'",
            f"BD=$(dirname \"$BT\")",
            f"BR=\"$BD/.{name}.revert.$$\"",
            f"BOLD=\"$BD/.{name}.puma-old.$$\"",
            "rm -rf \"$BR\" \"$BOLD\"",
            "mkdir \"$BR\"",
            "tar -xf \"$BB\" -C \"$BR\"",
        ]
        for rel, expected in bundle["orig_files"].items():
            lines += [
                f"got=$(md5 -q \"$BR/{name}/{rel}\")",
                f"[ \"$got\" = '{expected}' ] || "
                f"{{ echo '{name} backup content mismatch: {rel}'; exit 1; }}",
            ]
        lines += [
            f"chown -R root:wheel \"$BR/{name}\"",
            f"find \"$BR/{name}\" -type d -exec chmod 755 {{}} \\;",
            f"find \"$BR/{name}\" -type f -exec chmod 644 {{}} \\;",
        ]
        if executable:
            lines.append(
                f"if [ -f \"$BR/{name}/{executable}\" ]; then chmod 755 \"$BR/{name}/{executable}\"; fi"
            )
        lines += [
            "if [ -d \"$BT\" ]; then mv \"$BT\" \"$BOLD\"; fi",
            f"mv \"$BR/{name}\" \"$BT\"",
            "rm -rf \"$BR\" \"$BOLD\"",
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
    # Tiger ATS font refresh (ignore Jaguar).
    # NOTE: do NOT delete /Library/Caches/com.apple.ATS repair caches here.
    # After the Dec 2026 security update a cold boot with those caches
    # missing spins forever in ATS/WindowServer.  The restored
    # LucidaGrande.dfont is touched above (the copy uses -p and would
    # otherwise keep its 2005 mtime), so ATS notices the font swap.
    # Restore the original preference-pane cache if one was backed up.
    lines += [
        "for C in /Users/*/Library/Caches/com.apple.preferencepanes.cache "
        "/Library/Caches/com.apple.preferencepanes.cache; do",
        "  if [ -f \"$C.jagorig\" ]; then rm -f \"$C\"; mv \"$C.jagorig\" \"$C\"; fi",
        "done",
    ]
    # Clear the Dock icon cache so restored .icns/PNG icons take effect
    # (without this the Dock keeps showing transplanted icons after revert).
    lines += [
        "for C in /Library/Caches/com.apple.dock.iconcache.*; do",
        "  [ -f \"$C\" ] || continue",
        "  rm -f \"$C\"",
        "done",
    ]
    lines += DYLD_PRECACHE_LINES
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
            "  python3 scripts/revert.py jaguar user@192.168.64.3 password\n"
            "  python3 scripts/revert.py tiger user@192.168.64.4 -\n"
        ),
    )
    ap.add_argument("target", help="target OS: jaguar or tiger")
    ap.add_argument("host", help="target VM [user@]IP address or hostname")
    ap.add_argument(
        "password",
        help="SSH/sudo password for the target VM ('-' prompts securely)",
    )
    ap.add_argument(
        "--user",
        default=None,
        help="SSH username on target VM (or include user@ in host)",
    )
    ap.add_argument(
        "--port",
        default="22",
        help="SSH port on target VM (default: 22)",
    )
    ap.add_argument(
        "--config",
        default=None,
        metavar="PATH",
        help="optional vm.local-style config file for advanced overrides",
    )
    ap.add_argument(
        "--no-reboot",
        action="store_true",
        help="restore files without rebooting or verifying post-reboot state",
    )
    args = ap.parse_args()

    password = args.password
    if password == "-":
        password = getpass.getpass("SSH password: ")

    print_version_banner("revert")
    cfg = load_config(args.config)
    cfg["TARGET_OS"] = args.target
    host_user, host_only = split_user_host(args.host)
    cfg["TARGET_HOST"] = host_only
    if args.user or host_user:
        cfg["TARGET_USER"] = args.user or host_user
    cfg["TARGET_PORT"] = str(args.port)
    cfg["TARGET_SSH_PASS"] = password
    profile = get_profile(cfg)
    validate_remote_config(cfg)
    remote = Remote(cfg, args.config)

    print(f"Target: {profile['name']} ({args.host})")
    apply_tiger_variant(remote, cfg)
    print("Restoring pristine target files from backups...")
    out = remote.sudo_sh(make_revert_script(cfg), timeout=300)
    sys.stdout.write(out.decode("utf-8", "replace"))
    if b"REVERT_OK" not in out:
        raise SystemExit("Remote revert did not report success")

    if not args.no_reboot:
        import time

        settle = int(cfg.get("PRE_REBOOT_SETTLE", "30"))
        if settle > 0:
            print(f"Settling {settle}s before reboot...")
            time.sleep(settle)
            remote.sudo_sh("sync\n", timeout=60)
        remote.reboot_and_wait()
        time.sleep(5)
        remote.verify_installed("orig", cfg, profile)
        print("Verified restored original MD5s.")
        post_boot_health_check(remote, "revert")
        reenable_spotlight(remote)
    else:
        reenable_spotlight(remote)
        print("Skipping reboot; restored files activate on restart.")

    print("Revert complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
