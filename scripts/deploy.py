#!/usr/bin/env python3
"""Build Puma-on-Jaguar artifacts and deploy them to a Jaguar VM.

Run on the host.  Configuration is read from environment variables and/or an
untracked scripts/vm.local file; see scripts/deploylib.py for settings.

Reproducible build steps:
  - Extras.rsrc: merge Puma pxm# artwork into pristine Jaguar Extras.rsrc
  - HIToolbox: layout thumbs geometry + scrollbar frame/phase patches
  - HIServices: Puma text-shadow table
  - CoreGraphics: unquantized glyph bitmap path
  - LucidaGrande.dfont: Puma font
  - preference pane icons: Puma 10.1 TIFFs for the icons Jaguar changed
  - Clock.menu: Puma Clock bundle with class-name compatibility edits
  - Dock.app: Puma PDF-derived Dock background patterns + binary code cave
Then upload, back up pristine files, atomically install, rename font caches,
and (by default) reboot and verify MD5s.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from deploylib import (  # noqa: E402
    CLOCK_BUNDLE,
    DOCK_BUNDLE,
    PUMA_CLOCK_MD5,
    PUMA_EXTRAS_MD5,
    PUMA_FONT_MD5,
    TARGETS,
    Remote,
    font_rendering_patch_enabled,
    load_config,
    md5_file,
    print_version_banner,
    target_final_md5,
    upload_stage,
    validate_deploy_assets,
    validate_remote_config,
)


def run_tool(args: list[str]) -> None:
    print("+", " ".join(args))
    subprocess.run(args, check=True)


def build_artifacts(cfg: dict[str, str], orig_dir: Path, stage_dir: Path) -> None:
    puma_extras = Path(cfg.get("PUMA_EXTRAS", ""))
    puma_font = Path(cfg.get("PUMA_FONT", ""))
    puma_clock = Path(cfg.get("PUMA_CLOCK_BUNDLE", ""))
    puma_pref_panes = Path(cfg.get("PUMA_PREF_PANES", ""))
    puma_dock_resources = Path(cfg.get("PUMA_DOCK_RESOURCES", ""))
    if not cfg.get("PUMA_EXTRAS") or not puma_extras.exists():
        raise SystemExit("Set PUMA_EXTRAS to Puma 10.1 Extras.rsrc")
    if not cfg.get("PUMA_FONT") or not puma_font.exists():
        raise SystemExit("Set PUMA_FONT to Puma 10.1 LucidaGrande.dfont")
    if not cfg.get("PUMA_CLOCK_BUNDLE") or not puma_clock.is_dir():
        raise SystemExit("Set PUMA_CLOCK_BUNDLE to the extracted Puma 10.1 Clock.menu")
    if not cfg.get("PUMA_PREF_PANES") or not puma_pref_panes.is_dir():
        raise SystemExit("Set PUMA_PREF_PANES to Puma's PreferencePanes resource root")
    if not cfg.get("PUMA_DOCK_RESOURCES") or not puma_dock_resources.is_dir():
        raise SystemExit(
            "Set PUMA_DOCK_RESOURCES to Puma 10.1 Dock.app's Resources directory"
        )
    if md5_file(puma_extras) != PUMA_EXTRAS_MD5:
        raise SystemExit(f"Unexpected Puma Extras.rsrc MD5 for {puma_extras}")
    if md5_file(puma_font) != PUMA_FONT_MD5:
        raise SystemExit(f"Unexpected Puma LucidaGrande.dfont MD5 for {puma_font}")
    clock_bin = puma_clock / "Contents" / "MacOS" / "Clock"
    if not clock_bin.is_file() or md5_file(clock_bin) != PUMA_CLOCK_MD5:
        raise SystemExit(f"Unexpected Puma Clock binary MD5 for {clock_bin}")

    stage_dir.mkdir(parents=True, exist_ok=True)
    py = sys.executable or "python3"
    tools = ROOT / "tools"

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
    for t in TARGETS:
        rel = t.get("puma_rel")
        if not rel:
            continue
        src = puma_pref_panes / rel
        if not src.is_file():
            raise SystemExit(f"Missing Puma preference icon: {src}")
        shutil.copyfile(src, stage_dir / t["key"])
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

    for t in TARGETS:
        path = stage_dir / t["key"]
        got = md5_file(path)
        expected = target_final_md5(t, cfg)
        if got != expected:
            raise SystemExit(
                f"Built {t['name']} has MD5 {got}, expected {expected}"
            )


def make_install_script(cfg: dict[str, str]) -> str:
    backup_dir = cfg.get("BACKUP_DIR", "/var/backups")
    remote_stage = "/tmp/puma-on-jaguar-stage"
    lines = [
        "set -e",
        f"BACKUP_DIR='{backup_dir}'",
        "mkdir -p \"$BACKUP_DIR\"",
        "chmod 700 \"$BACKUP_DIR\"",
        # Verify staged artifacts and backup/current state before changes.
    ]
    for t in TARGETS:
        expected_final = target_final_md5(t, cfg)
        lines += [
            f"T='{t['path']}'",
            f"B=\"$BACKUP_DIR/{t['backup']}\"",
            f"S='{remote_stage}/{t['key']}'",
            f"got=$(md5 -q \"$S\")",
            f"[ \"$got\" = '{expected_final}' ] || "
            f"{{ echo 'Staged MD5 mismatch: {t['name']}'; exit 1; }}",
            f"if [ -f \"$B\" ]; then got=$(md5 -q \"$B\"); "
            f"[ \"$got\" = '{t['orig_md5']}' ] || "
            f"{{ echo 'Existing backup MD5 mismatch: {t['name']}'; exit 1; }}; "
            f"else got=$(md5 -q \"$T\"); "
            f"[ \"$got\" = '{t['orig_md5']}' ] || "
            f"{{ echo 'Current file is not pristine and backup is missing: {t['name']}'; exit 1; }}; fi",
        ]
    # Clock.menu bundle: verify staged files and ensure an original bundle backup.
    cb = CLOCK_BUNDLE
    lines += [
        f"CS='{remote_stage}/{cb['key']}'",
        f"CT='{cb['path']}'",
        f"CB=\"$BACKUP_DIR/{cb['backup']}\"",
        "[ -d \"$CT\" ] || { echo 'Clock.menu is missing'; exit 1; }",
    ]
    for rel, expected in cb["final_files"].items():
        lines += [
            f"got=$(md5 -q \"$CS/{rel}\")",
            f"[ \"$got\" = '{expected}' ] || "
            f"{{ echo 'Staged MD5 mismatch: Clock.menu/{rel}'; exit 1; }}",
        ]
    orig_info = cb["orig_files"]["Contents/Info.plist"]
    lines += [
        "if [ ! -f \"$CB\" ]; then "
        f"got=$(md5 -q \"$CT/Contents/Info.plist\"); "
        f"[ \"$got\" = '{orig_info}' ] || "
        "{ echo 'Current Clock.menu is not pristine and backup is missing'; exit 1; }; "
        "tar -cf \"$CB\" -C \"$(dirname \"$CT\")\" \"$(basename \"$CT\")\"; fi",
    ]
    # Dock.app bundle: verify staged files and ensure an original bundle backup.
    db = DOCK_BUNDLE
    lines += [
        f"DS='{remote_stage}/{db['key']}'",
        f"DT='{db['path']}'",
        f"DB=\"$BACKUP_DIR/{db['backup']}\"",
        "[ -d \"$DT\" ] || { echo 'Dock.app is missing'; exit 1; }",
    ]
    for rel, expected in db["final_files"].items():
        lines += [
            f"got=$(md5 -q \"$DS/{rel}\")",
            f"[ \"$got\" = '{expected}' ] || "
            f"{{ echo 'Staged MD5 mismatch: Dock.app/{rel}'; exit 1; }}",
        ]
    lines += [
        "if [ ! -f \"$DB\" ]; then "
        f"got=$(md5 -q \"$DT/Contents/MacOS/Dock\"); "
        f"[ \"$got\" = '{db['orig_binary']}' ] || "
        "{ echo 'Current Dock.app is not pristine and backup is missing'; exit 1; }; "
        "tar -cf \"$DB\" -C \"$(dirname \"$DT\")\" \"$(basename \"$DT\")\"; "
        "else "
        "DCK=/tmp/puma-dock-backup-check.$$; rm -rf \"$DCK\"; mkdir -p \"$DCK\"; "
        "tar -xf \"$DB\" -C \"$DCK\"; "
        f"got=$(md5 -q \"$DCK/Dock.app/Contents/MacOS/Dock\"); "
        f"[ \"$got\" = '{db['orig_binary']}' ] || "
        "{ echo 'Existing Dock.app backup MD5 mismatch'; rm -rf \"$DCK\"; exit 1; }; "
        "rm -rf \"$DCK\"; fi",
    ]
    # Create missing backups, preserving permissions.
    for t in TARGETS:
        lines += [
            f"B=\"$BACKUP_DIR/{t['backup']}\"",
            f"if [ ! -f \"$B\" ]; then cp -p '{t['path']}' \"$B\"; fi",
        ]
    # Stage into each target directory and atomically rename.
    for t in TARGETS:
        lines += [
            f"T='{t['path']}'",
            f"S='{remote_stage}/{t['key']}'",
            "D=$(dirname \"$T\"); N=$(basename \"$T\")",
            "TMP=\"$D/.$N.puma-new.$$\"",
            "cp \"$S\" \"$TMP\"",
            "chown root:wheel \"$TMP\"",
            f"chmod {t['mode']} \"$TMP\"",
            "mv \"$TMP\" \"$T\"",
        ]
    # Install Clock.menu as a clean directory bundle, swapping it in place.
    lines += [
        "CD=$(dirname \"$CT\")",
        "CTMP=\"$CD/.Clock.menu.puma-new.$$\"",
        "COLD=\"$CD/.Clock.menu.puma-old.$$\"",
        "rm -rf \"$CTMP\" \"$COLD\"",
        "cp -R \"$CS\" \"$CTMP\"",
        "chown -R root:wheel \"$CTMP\"",
        "find \"$CTMP\" -type d -exec chmod 755 {} \\;",
        "find \"$CTMP\" -type f -exec chmod 644 {} \\;",
        "chmod 755 \"$CTMP/Contents/MacOS/Clock\"",
        "mv \"$CT\" \"$COLD\"",
        "mv \"$CTMP\" \"$CT\"",
        "rm -rf \"$COLD\"",
    ]
    # Install Dock.app as a clean directory bundle, swapping it in place.
    lines += [
        "DD=$(dirname \"$DT\")",
        "DTMP=\"$DD/.Dock.app.puma-new.$$\"",
        "DOLD=\"$DD/.Dock.app.puma-old.$$\"",
        "rm -rf \"$DTMP\" \"$DOLD\"",
        "cp -R \"$DS\" \"$DTMP\"",
        "chown -R root:wheel \"$DTMP\"",
        "find \"$DTMP\" -type d -exec chmod 755 {} \\;",
        "find \"$DTMP\" -type f -exec chmod 644 {} \\;",
        "chmod 755 \"$DTMP/Contents/MacOS/Dock\"",
        "mv \"$DT\" \"$DOLD\"",
        "mv \"$DTMP\" \"$DT\"",
        "rm -rf \"$DOLD\"",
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
    # Invalidate the preference-pane icon cache so it is rebuilt with the
    # Puma TIFFs on next System Preferences launch.
    lines += [
        "for C in /Users/*/Library/Caches/com.apple.preferencepanes.cache "
        "/Library/Caches/com.apple.preferencepanes.cache; do",
        "  [ -f \"$C\" ] || continue",
        "  if [ -f \"$C.jagorig\" ]; then rm -f \"$C\"; else mv \"$C\" \"$C.jagorig\"; fi",
        "done",
    ]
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
            "  python3 scripts/deploy.py\n"
            "  python3 scripts/deploy.py --no-reboot\n"
            "  python3 scripts/deploy.py --no-font-rendering-patch\n"
            "  python3 scripts/deploy.py --config scripts/vm.local\n"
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
        help="install files without rebooting or verifying post-reboot state",
    )
    font_group = ap.add_mutually_exclusive_group()
    font_group.add_argument(
        "--font-rendering-patch",
        dest="font_rendering_patch",
        action="store_true",
        default=None,
        help="apply the Puma CoreGraphics glyph-rendering patch (default)",
    )
    font_group.add_argument(
        "--no-font-rendering-patch",
        dest="font_rendering_patch",
        action="store_false",
        help="keep Jaguar's native CoreGraphics glyph rendering instead of patching it",
    )
    args = ap.parse_args()

    print_version_banner("deploy")
    cfg = load_config(args.config)
    if args.font_rendering_patch is not None:
        cfg["FONT_RENDERING_PATCH"] = "1" if args.font_rendering_patch else "0"
    validate_remote_config(cfg)
    validate_deploy_assets(cfg)
    build_dir = Path(cfg["BUILD_DIR"])
    orig_dir = build_dir / "original"
    stage_dir = build_dir / "stage"
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)

    remote = Remote(cfg, args.config)
    print("Fetching pristine Jaguar originals (or verifying backups)...")
    remote.fetch_pristine_originals(orig_dir)

    print("Building patched artifacts...")
    build_artifacts(cfg, orig_dir, stage_dir)
    print("Built artifacts:")
    for t in TARGETS:
        print(f"  {t['name']}: {target_final_md5(t, cfg)}")
    print(f"  Clock.menu/Contents/MacOS/Clock: {CLOCK_BUNDLE['final_files']['Contents/MacOS/Clock']}")
    print(f"  Dock.app/Contents/MacOS/Dock: {DOCK_BUNDLE['final_files']['Contents/MacOS/Dock']}")

    print("Uploading staged artifacts...")
    upload_stage(remote, stage_dir, cfg)

    print("Installing atomically on Jaguar...")
    out = remote.sudo_sh(make_install_script(cfg), timeout=120)
    sys.stdout.write(out.decode("utf-8", "replace"))
    if b"DEPLOY_OK" not in out:
        raise SystemExit("Remote install did not report success")

    if not args.no_reboot:
        remote.reboot_and_wait()
        sleep_after = 5
        import time

        time.sleep(sleep_after)
        remote.verify_installed("final", cfg)
        print("Verified installed MD5s.")
    else:
        print("Skipping reboot; binaries/resources activate on restart.")

    print("Deploy complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
