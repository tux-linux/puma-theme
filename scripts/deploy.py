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
    PUMA_EXTRAS_MD5,
    PUMA_FONT_MD5,
    TARGETS,
    Remote,
    load_config,
    md5_file,
    print_version_banner,
    upload_stage,
)


def run_tool(args: list[str]) -> None:
    print("+", " ".join(args))
    subprocess.run(args, check=True)


def build_artifacts(cfg: dict[str, str], orig_dir: Path, stage_dir: Path) -> None:
    puma_extras = Path(cfg.get("PUMA_EXTRAS", ""))
    puma_font = Path(cfg.get("PUMA_FONT", ""))
    if not cfg.get("PUMA_EXTRAS") or not puma_extras.exists():
        raise SystemExit("Set PUMA_EXTRAS to Puma 10.1 Extras.rsrc")
    if not cfg.get("PUMA_FONT") or not puma_font.exists():
        raise SystemExit("Set PUMA_FONT to Puma 10.1 LucidaGrande.dfont")
    if md5_file(puma_extras) != PUMA_EXTRAS_MD5:
        raise SystemExit(f"Unexpected Puma Extras.rsrc MD5 for {puma_extras}")
    if md5_file(puma_font) != PUMA_FONT_MD5:
        raise SystemExit(f"Unexpected Puma LucidaGrande.dfont MD5 for {puma_font}")

    stage_dir.mkdir(parents=True, exist_ok=True)
    py = sys.executable or "python3"
    tools = ROOT / "tools"

    # CoreGraphics
    run_tool([
        py, str(tools / "patch_coregraphics_text.py"),
        "--input", str(orig_dir / "CoreGraphics"),
        "--output", str(stage_dir / "CoreGraphics"),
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

    for t in TARGETS:
        path = stage_dir / t["key"]
        got = md5_file(path)
        if got != t["final_md5"]:
            raise SystemExit(
                f"Built {t['name']} has MD5 {got}, expected {t['final_md5']}"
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
        lines += [
            f"T='{t['path']}'",
            f"B=\"$BACKUP_DIR/{t['backup']}\"",
            f"S='{remote_stage}/{t['key']}'",
            f"got=$(md5 -q \"$S\")",
            f"[ \"$got\" = '{t['final_md5']}' ] || "
            f"{{ echo 'Staged MD5 mismatch: {t['name']}'; exit 1; }}",
            f"if [ -f \"$B\" ]; then got=$(md5 -q \"$B\"); "
            f"[ \"$got\" = '{t['orig_md5']}' ] || "
            f"{{ echo 'Existing backup MD5 mismatch: {t['name']}'; exit 1; }}; "
            f"else got=$(md5 -q \"$T\"); "
            f"[ \"$got\" = '{t['orig_md5']}' ] || "
            f"{{ echo 'Current file is not pristine and backup is missing: {t['name']}'; exit 1; }}; fi",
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
    lines += [
        f"rm -rf '{remote_stage}'",
        "sync",
        "echo DEPLOY_OK",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default=None, help="path to vm.local config")
    ap.add_argument("--no-reboot", action="store_true")
    args = ap.parse_args()

    print_version_banner("deploy")
    cfg = load_config(args.config)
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
        print(f"  {t['name']}: {t['final_md5']}")

    print("Uploading staged artifacts...")
    upload_stage(remote, stage_dir)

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
        remote.verify_installed("final")
        print("Verified installed MD5s.")
    else:
        print("Skipping reboot; binaries/resources activate on restart.")

    print("Deploy complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
