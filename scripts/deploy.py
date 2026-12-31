#!/usr/bin/env python3
"""Build and deploy Puma theme artifacts to a Jaguar or Tiger VM.

Usage:
  python3 scripts/deploy.py <target> <host-or-ip> <ssh-password> [options]

Examples:
  python3 scripts/deploy.py jaguar user@192.168.64.3 password
  python3 scripts/deploy.py tiger user@192.168.64.4 password
  python3 scripts/deploy.py tiger user@192.168.64.4 -   # prompt for password
  python3 scripts/deploy.py tiger user@192.168.64.4 password --no-reboot

No environment variables are required.  Puma's resources are read from the
local fetched asset directory (default: work/puma/), populated by
scripts/fetch_puma.py.
"""

from __future__ import annotations

import argparse
import getpass
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from deploylib import (  # noqa: E402
    apply_tiger_variant,
    CLOCK_BUNDLE,
    CLOCK_BUNDLE_TIGER,
    DOCK_BUNDLE,
    DYLD_PRECACHE_LINES,
    PUMA_CLOCK_MD5,
    PUMA_EXTRAS_MD5,
    PUMA_FONT_MD5,
    Remote,
    SPOTLIGHT_DISABLE_LINES,
    font_rendering_patch_enabled,
    get_profile,
    load_config,
    split_user_host,
    md5_file,
    post_boot_health_check,
    print_version_banner,
    reenable_spotlight,
    target_final_md5,
    upload_stage,
    validate_deploy_assets,
    validate_remote_config,
)

# Backward-compatible names used below for the Jaguar profile.
TARGETS = [
    t for t in get_profile("jaguar")["targets"]
]


def run_tool(args: list[str]) -> None:
    print("+", " ".join(args))
    subprocess.run(args, check=True)


def build_artifacts(cfg: dict[str, str], orig_dir: Path, stage_dir: Path) -> None:
    profile = get_profile(cfg)
    target = profile["key"]
    py = sys.executable or "python3"
    tools = ROOT / "tools"

    stage_dir.mkdir(parents=True, exist_ok=True)

    if target == "jaguar":
        puma_extras = Path(cfg.get("PUMA_EXTRAS", ""))
        puma_font = Path(cfg.get("PUMA_FONT", ""))
        puma_clock = Path(cfg.get("PUMA_CLOCK_BUNDLE", ""))
        puma_pref_panes = Path(cfg.get("PUMA_PREF_PANES", ""))
        puma_dock_resources = Path(cfg.get("PUMA_DOCK_RESOURCES", ""))
        puma_finder_localized = Path(cfg.get("PUMA_FINDER_LOCALIZED", ""))
        puma_finder_toolbar = Path(cfg.get("PUMA_FINDER_TOOLBAR", ""))
        puma_finder_computer = Path(cfg.get("PUMA_FINDER_COMPUTER", ""))
        if md5_file(puma_extras) != PUMA_EXTRAS_MD5:
            raise SystemExit(f"Unexpected Puma Extras.rsrc MD5 for {puma_extras}")
        if md5_file(puma_font) != PUMA_FONT_MD5:
            raise SystemExit(f"Unexpected Puma LucidaGrande.dfont MD5 for {puma_font}")
        clock_bin = puma_clock / "Contents" / "MacOS" / "Clock"
        if not clock_bin.is_file() or md5_file(clock_bin) != PUMA_CLOCK_MD5:
            raise SystemExit(f"Unexpected Puma Clock binary MD5 for {clock_bin}")

        # CoreGraphics
        if font_rendering_patch_enabled(cfg):
            run_tool([
                py, str(tools / "patch_coregraphics_text.py"),
                "--input", str(orig_dir / "CoreGraphics"),
                "--output", str(stage_dir / "CoreGraphics"),
            ])
        else:
            print("Skipping CoreGraphics font-rendering patch (keeping Jaguar glyph rendering)")
            shutil.copyfile(orig_dir / "CoreGraphics", stage_dir / "CoreGraphics")
        # AppKit push-button text shadows (Puma NSButtonCell _setTextShadow).
        run_tool([
            py, str(tools / "patch_appkit_jaguar.py"),
            "--input", str(orig_dir / "AppKit"),
            "--output", str(stage_dir / "AppKit"),
        ])
        # HIServices
        run_tool([
            py, str(tools / "patch_text_shadows.py"),
            "--input", str(orig_dir / "HIServices"),
            "--output", str(stage_dir / "HIServices"),
        ])
        # HIToolbox: layout patch then track patch
        layout_tmp = stage_dir / "HIToolbox.layout"
        run_tool([
            py, str(tools / "patch_hitoolbox_layout.py"),
            "--input", str(orig_dir / "HIToolbox"),
            "--output", str(layout_tmp),
        ])
        run_tool([
            py, str(tools / "patch_hitoolbox_track.py"),
            "--input", str(layout_tmp),
            "--output", str(stage_dir / "HIToolbox"),
        ])
        layout_tmp.unlink()
        # Extras.rsrc
        run_tool([
            py, str(tools / "build_extras.py"),
            "--puma", str(puma_extras),
            "--jaguar", str(orig_dir / "Extras"),
            "--out", str(stage_dir / "Extras"),
            "--report", str(stage_dir / "extras-report.txt"),
        ])
        # LucidaGrande.dfont
        shutil.copyfile(puma_font, stage_dir / "LucidaGrande")
        # Puma preference pane icons that changed between 10.1 and 10.2.
        for t in profile["targets"]:
            rel = t.get("puma_rel")
            if not rel:
                continue
            src = puma_pref_panes / rel
            if not src.is_file():
                raise SystemExit(f"Missing Puma preference icon: {src}")
            shutil.copyfile(src, stage_dir / t["key"])
        # Puma Finder toolbar arrow PICTs/layout and Computer icon.
        run_tool([
            py, str(tools / "build_finder_jaguar.py"),
            "--jaguar-localized", str(orig_dir / "FinderLocalized"),
            "--jaguar-toolbar", str(orig_dir / "FinderToolbar"),
            "--puma-localized", str(puma_finder_localized),
            "--puma-toolbar", str(puma_finder_toolbar),
            "--puma-computer-icon", str(puma_finder_computer),
            "--out-localized", str(stage_dir / "FinderLocalized"),
            "--out-toolbar", str(stage_dir / "FinderToolbar"),
            "--out-computer-icon", str(stage_dir / "FinderComputerIcon"),
        ])
        # Puma Clock.menu with class-name compatibility edits for Jaguar.
        run_tool([
            py, str(tools / "patch_clock_bundle.py"),
            "--input", str(puma_clock),
            "--output", str(stage_dir / CLOCK_BUNDLE["key"]),
        ])
        for rel, expected in CLOCK_BUNDLE["final_files"].items():
            got = md5_file(stage_dir / CLOCK_BUNDLE["key"] / rel)
            if got != expected:
                raise SystemExit(
                    f"Built Clock.menu/{rel} has MD5 {got}, expected {expected}"
                )
        # Puma-style Dock.app: Puma PDF-derived patterns painted by a PPC code cave.
        run_tool([
            py, str(tools / "patch_dock.py"),
            "--input", str(orig_dir / DOCK_BUNDLE["key"]),
            "--puma-resources", str(puma_dock_resources),
            "--output", str(stage_dir / DOCK_BUNDLE["key"]),
        ])
        for rel, expected in DOCK_BUNDLE["final_files"].items():
            got = md5_file(stage_dir / DOCK_BUNDLE["key"] / rel)
            if got != expected:
                raise SystemExit(
                    f"Built Dock.app/{rel} has MD5 {got}, expected {expected}"
                )

    elif target == "tiger":
        puma_extras = Path(cfg.get("PUMA_EXTRAS", ""))
        puma_clock = Path(cfg.get("PUMA_CLOCK_BUNDLE", ""))
        if md5_file(puma_extras) != PUMA_EXTRAS_MD5:
            raise SystemExit(f"Unexpected Puma Extras.rsrc MD5 for {puma_extras}")
        clock_bin = puma_clock / "Contents" / "MacOS" / "Clock"
        if not clock_bin.is_file() or md5_file(clock_bin) != PUMA_CLOCK_MD5:
            raise SystemExit(f"Unexpected Puma Clock binary MD5 for {clock_bin}")
        # Extras.rsrc with Tiger-specific chrome/control remaps.
        run_tool([
            py, str(tools / "build_extras_tiger.py"),
            "--puma", str(puma_extras),
            "--tiger", str(orig_dir / "Extras"),
            "--out", str(stage_dir / "Extras"),
        ])
        # Tiger keeps HIServices pristine; menu shadows come from the
        # scoped HIToolbox cave (which also covers the bold application name).
        shutil.copyfile(orig_dir / "HIServices", stage_dir / "HIServices")
        # Menu-bar chrome, per-title lines and scoped text shadow.
        run_tool([
            py, str(tools / "patch_hitoolbox_tiger.py"),
            "--input", str(orig_dir / "HIToolbox"),
            "--output", str(stage_dir / "HIToolbox"),
        ])
        # AppKit push-button text shadows (Puma NSButtonCell _setTextShadow).
        run_tool([
            py, str(tools / "patch_appkit_tiger.py"),
            "--input", str(orig_dir / "AppKit"),
            "--output", str(stage_dir / "AppKit"),
        ])
        # NOTE: LucidaGrande is intentionally NOT deployed on Tiger.
        # Puma's 10.1 LucidaGrande (even with OS/2/gasp grafted) is not fully
        # ATS-compatible on 10.4.11 and caused fallback rendering, slowness, and
        # Clock.menu disappearing after reboot. Keep Tiger's original font.
        # Spotlight menu-bar item gets Puma pinstripes instead of Aqua capsule,
        # and the selected status item + popup header get Puma's blue pinstripes.
        run_tool([
            py, str(tools / "build_search_widget_tiger.py"),
            "--normal1", str(orig_dir / "SearchWidgetNormal1"),
            "--normal6", str(orig_dir / "SearchWidgetNormal6"),
            "--out1", str(stage_dir / "SearchWidgetNormal1"),
            "--out6", str(stage_dir / "SearchWidgetNormal6"),
        ])
        run_tool([
            py, str(tools / "build_search_spotlight_tiger.py"),
            "--resources", str(orig_dir),
            "--out", str(stage_dir),
        ])
        # Puma Finder app icon, Find icon and Computer (iMac) icon.
        shutil.copyfile(Path(cfg.get("PUMA_FINDER_ICNS", "")), stage_dir / "FinderIcon")
        shutil.copyfile(Path(cfg.get("PUMA_FIND_ICNS", "")), stage_dir / "FindIcon")
        shutil.copyfile(Path(cfg.get("PUMA_FINDER_COMPUTER", "")), stage_dir / "ComputerIcon")
        shutil.copyfile(Path(cfg.get("PUMA_FINDER_ICNS", "")), stage_dir / "FinderCoreIcon")
        shutil.copyfile(Path(cfg.get("PUMA_HOME_ICNS", "")), stage_dir / "HomeFolderIcon")
        # Puma Clock.menu with class-name compatibility edits for Tiger.
        run_tool([
            py, str(tools / "patch_clock_bundle.py"),
            "--input", str(puma_clock),
            "--output", str(stage_dir / CLOCK_BUNDLE_TIGER["key"]),
        ])
        for rel, expected in CLOCK_BUNDLE_TIGER["final_files"].items():
            got = md5_file(stage_dir / CLOCK_BUNDLE_TIGER["key"] / rel)
            if got != expected:
                raise SystemExit(
                    f"Built Clock.menu/{rel} has MD5 {got}, expected {expected}"
                )
        # Puma-style Dock.app: Puma PDF-derived patterns painted by a PPC cave.
        run_tool([
            py, str(tools / "patch_dock_tiger.py"),
            "--input", str(orig_dir / "Dock"),
            "--puma-resources", str(Path(cfg.get("PUMA_DOCK_RESOURCES", ""))),
            "--output", str(stage_dir / "Dock"),
        ])

    for t in profile["targets"]:
        path = stage_dir / t["key"]
        got = md5_file(path)
        expected = target_final_md5(t, cfg)
        if got != expected:
            raise SystemExit(
                f"Built {t['name']} has MD5 {got}, expected {expected}"
            )


def _bundle_verify_lines(bundle: dict, var: str, files: dict, indent: str = "") -> list[str]:
    out = []
    for rel, expected in files.items():
        out.append(
            f"{indent}got=$(md5 -q \"${var}/{rel}\"); "
            f"[ \"$got\" = '{expected}' ] || "
            f"{{ echo 'MD5 mismatch: {bundle['name']}/{rel}'; exit 1; }}"
        )
    return out


def make_install_script(cfg: dict[str, str]) -> str:
    profile = get_profile(cfg)
    backup_dir = cfg.get("BACKUP_DIR", "/var/backups")
    remote_stage = "/tmp/puma-on-jaguar-stage"
    lines = [
        "set -e",
        f"BACKUP_DIR='{backup_dir}'",
        "mkdir -p \"$BACKUP_DIR\"",
        "chmod 700 \"$BACKUP_DIR\"",
    ]
    # Pause Spotlight indexing before touching any files (see deploylib
    # first-boot storm note); re-enabled after post-boot verification.
    lines += SPOTLIGHT_DISABLE_LINES
    # Verify staged artifacts and backup/current state before changes.
    for t in profile["targets"]:
        expected_final = target_final_md5(t, cfg)
        lines += [
            f"T='{t['path']}'",
            f"B=\"$BACKUP_DIR/{t['backup']}\"",
            f"S='{remote_stage}/{t['key']}'",
            "got=$(md5 -q \"$S\")",
            f"[ \"$got\" = '{expected_final}' ] || "
            f"{{ echo 'Staged MD5 mismatch: {t['name']}'; exit 1; }}",
            f"if [ -f \"$B\" ]; then got=$(md5 -q \"$B\"); "
            f"[ \"$got\" = '{t['orig_md5']}' ] || "
            f"{{ echo 'Existing backup MD5 mismatch: {t['name']}'; exit 1; }}; "
            f"else got=$(md5 -q \"$T\"); "
            f"[ \"$got\" = '{t['orig_md5']}' ] || "
            f"{{ echo 'Current file is not pristine and backup is missing: {t['name']}'; exit 1; }}; fi",
        ]

    for bundle in profile.get("bundles", []):
        key = bundle["key"]
        lines += [
            f"BS='{remote_stage}/{key}'",
            f"BT='{bundle['path']}'",
            f"BB=\"$BACKUP_DIR/{bundle['backup']}\"",
            f"[ -d \"$BT\" ] || {{ echo '{bundle['name']} is missing'; exit 1; }}",
        ]
        for rel, expected in bundle["final_files"].items():
            lines += [
                f"got=$(md5 -q \"$BS/{rel}\")",
                f"[ \"$got\" = '{expected}' ] || "
                f"{{ echo 'Staged MD5 mismatch: {bundle['name']}/{rel}'; exit 1; }}",
            ]
        lines.append("if [ ! -f \"$BB\" ]; then")
        for rel, expected in bundle["orig_files"].items():
            lines.append(
                f"  got=$(md5 -q \"$BT/{rel}\"); "
                f"[ \"$got\" = '{expected}' ] || "
                f"{{ echo 'Current {bundle['name']} is not pristine and backup is missing: {rel}'; exit 1; }}"
            )
        lines.append(
            "  tar -cf \"$BB\" -C \"$(dirname \"$BT\")\" \"$(basename \"$BT\")\""
        )
        lines.append("else")
        lines.append(f"  BCHK=/tmp/puma-bundle-backup-check-{key}.$$; rm -rf \"$BCHK\"; mkdir -p \"$BCHK\"")
        lines.append("  tar -xf \"$BB\" -C \"$BCHK\"")
        for rel, expected in bundle["orig_files"].items():
            lines.append(
                f"  got=$(md5 -q \"$BCHK/{bundle['name']}/{rel}\"); "
                f"[ \"$got\" = '{expected}' ] || "
                f"{{ echo 'Existing {bundle['name']} backup MD5 mismatch: {rel}'; rm -rf \"$BCHK\"; exit 1; }}"
            )
        lines.append("  rm -rf \"$BCHK\"")
        lines.append("fi")

    # Create missing file backups, preserving permissions.
    for t in profile["targets"]:
        lines += [
            f"B=\"$BACKUP_DIR/{t['backup']}\"",
            f"if [ ! -f \"$B\" ]; then cp -p '{t['path']}' \"$B\"; fi",
        ]
    # Stage files into each target directory and atomically rename.
    # Skip files already at the target MD5 to avoid needless HFS+ journal /
    # Spotlight churn right before a reboot (see deploylib first-boot note).
    for t in profile["targets"]:
        expected_final = target_final_md5(t, cfg)
        lines += [
            f"T='{t['path']}'",
            f"S='{remote_stage}/{t['key']}'",
            f"if [ \"$(md5 -q \"$T\")\" = '{expected_final}' ]; then "
            f"echo 'up-to-date: {t['name']}'; "
            "else "
            "D=$(dirname \"$T\"); N=$(basename \"$T\")",
            "TMP=\"$D/.$N.puma-new.$$\"",
            "cp \"$S\" \"$TMP\"",
            "chown root:wheel \"$TMP\"",
            f"chmod {t['mode']} \"$TMP\"",
            "mv \"$TMP\" \"$T\"",
            "fi",
        ]
    # Install bundle directories atomically by directory swap.
    for bundle in profile.get("bundles", []):
        key = bundle["key"]
        executable = bundle.get("executable", "")
        lines += [
            f"BS='{remote_stage}/{key}'",
            f"BT='{bundle['path']}'",
            f"BD=$(dirname \"$BT\")",
            f"BN=$(basename \"$BT\")",
            f"BTMP=\"$BD/.$BN.puma-new.$$\"",
            f"BOLD=\"$BD/.$BN.puma-old.$$\"",
            "rm -rf \"$BTMP\" \"$BOLD\"",
            f"cp -R \"$BS\" \"$BTMP\"",
            "chown -R root:wheel \"$BTMP\"",
            "find \"$BTMP\" -type d -exec chmod 755 {} \\;",
            "find \"$BTMP\" -type f -exec chmod 644 {} \\;",
        ]
        if executable:
            lines.append(f"chmod 755 \"$BTMP/{executable}\"")
        lines += [
            "mv \"$BT\" \"$BOLD\"",
            "mv \"$BTMP\" \"$BT\"",
            "rm -rf \"$BOLD\"",
        ]

    # Rename/remove stale font caches; keep first originals as .jagorig.
    for cache in (
        "/System/Library/Fonts/.coveredCharCache",
        "/System/Library/Fonts/.default.fcache",
        "/Library/Fonts/.default.fcache",
    ):
        lines += [
            f"C='{cache}'",
            "if [ -f \"$C\" ]; then "
            "if [ -f \"$C.jagorig\" ]; then rm -f \"$C\"; else mv \"$C\" \"$C.jagorig\"; fi; fi",
        ]
    # Tiger ATS font refresh (ignore absent paths on Jaguar).
    # NOTE: do NOT delete /Library/Caches/com.apple.ATS repair caches here.
    # After the Dec 2026 security update a cold boot with those caches
    # missing spins forever in ATS/WindowServer.  Font swaps are picked up
    # via fresh mtimes: deploy copies the font without -p and revert touches
    # the restored font.
    # Invalidate the preference-pane icon cache so it is rebuilt with the
    # Puma TIFFs on next System Preferences launch.
    lines += [
        "for C in /Users/*/Library/Caches/com.apple.preferencepanes.cache "
        "/Library/Caches/com.apple.preferencepanes.cache; do",
        "  [ -f \"$C\" ] || continue",
        "  if [ -f \"$C.jagorig\" ]; then rm -f \"$C\"; else mv \"$C\" \"$C.jagorig\"; fi",
        "done",
    ]
    # Clear the Dock icon cache so transplanted .icns/PNG icons take effect.
    lines += [
        "for C in /Library/Caches/com.apple.dock.iconcache.*; do",
        "  [ -f \"$C\" ] || continue",
        "  rm -f \"$C\"",
        "done",
    ]
    lines += DYLD_PRECACHE_LINES
    lines += [
        f"rm -rf '{remote_stage}'",
        "sync",
        "echo DEPLOY_OK",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python3 scripts/deploy.py jaguar user@192.168.64.3 password\n"
            "  python3 scripts/deploy.py tiger user@192.168.64.4 -\n"
            "  python3 scripts/deploy.py tiger user@192.168.64.4 password --no-reboot\n"
            "  python3 scripts/deploy.py jaguar user@192.168.64.3 password --no-font-rendering-patch\n"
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
        help="install files without rebooting or verifying post-reboot state",
    )
    font_group = ap.add_mutually_exclusive_group()
    font_group.add_argument(
        "--font-rendering-patch",
        dest="font_rendering_patch",
        action="store_true",
        default=None,
        help="apply the Puma CoreGraphics glyph-rendering patch (Jaguar)",
    )
    font_group.add_argument(
        "--no-font-rendering-patch",
        dest="font_rendering_patch",
        action="store_false",
        help="keep Jaguar's native CoreGraphics glyph rendering (Jaguar)",
    )
    args = ap.parse_args()

    password = args.password
    if password == "-":
        password = getpass.getpass("SSH password: ")

    print_version_banner("deploy")
    cfg = load_config(args.config)
    cfg["TARGET_OS"] = args.target
    host_user, host_only = split_user_host(args.host)
    cfg["TARGET_HOST"] = host_only
    if args.user or host_user:
        cfg["TARGET_USER"] = args.user or host_user
    cfg["TARGET_PORT"] = str(args.port)
    cfg["TARGET_SSH_PASS"] = password
    if args.font_rendering_patch is not None:
        cfg["FONT_RENDERING_PATCH"] = "1" if args.font_rendering_patch else "0"

    profile = get_profile(cfg)
    validate_remote_config(cfg)
    validate_deploy_assets(cfg, profile)

    build_dir = Path(cfg.get("BUILD_DIR") or (ROOT / "build" / f"deploy-{profile['key']}"))
    cfg["BUILD_DIR"] = str(build_dir)
    orig_dir = build_dir / "original"
    stage_dir = build_dir / "stage"
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)

    remote = Remote(cfg, args.config)
    print(f"Target: {profile['name']} ({args.host})")
    apply_tiger_variant(remote, cfg)
    print("Fetching pristine target originals (or verifying backups)...")
    remote.fetch_pristine_originals(orig_dir, profile)

    print("Building patched artifacts...")
    build_artifacts(cfg, orig_dir, stage_dir)
    print("Built artifacts:")
    for t in profile["targets"]:
        print(f"  {t['name']}: {target_final_md5(t, cfg)}")
    for bundle in profile.get("bundles", []):
        for rel, expected in bundle["final_files"].items():
            if rel == bundle.get("executable", ""):
                print(f"  {bundle['name']}/{rel}: {expected}")

    print("Uploading staged artifacts...")
    upload_stage(remote, stage_dir, cfg, profile)

    print("Installing atomically on target...")
    out = remote.sudo_sh(make_install_script(cfg), timeout=300)
    sys.stdout.write(out.decode("utf-8", "replace"))
    if b"DEPLOY_OK" not in out:
        raise SystemExit("Remote install did not report success")

    if not args.no_reboot:
        import time

        # Let the guest's disk journal / metadata / mds backlog drain while
        # idle before rebooting.  Rebooting instantly after ~150 MB of system
        # file replacements caused the first post-deploy boot to spend minutes
        # pegged in kernel/sys time at the loginwindow splash; subsequent
        # reboots of the exact same files are fast.  Keep Spotlight paused
        # during this settle window.
        settle = int(cfg.get("PRE_REBOOT_SETTLE", "30"))
        if settle > 0:
            print(f"Settling {settle}s before reboot...")
            time.sleep(settle)
            remote.sudo_sh("sync\n", timeout=60)
        remote.reboot_and_wait()
        time.sleep(5)
        remote.verify_installed("final", cfg, profile)
        print("Verified installed MD5s.")
        post_boot_health_check(remote, "deploy")
        reenable_spotlight(remote)
    else:
        reenable_spotlight(remote)
        print("Skipping reboot; binaries/resources activate on restart.")

    print("Deploy complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
