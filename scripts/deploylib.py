#!/usr/bin/env python3
"""Shared helpers for deploying/reverting Puma-on-Jaguar on a Jaguar VM.

Nothing in this file contains VM addresses or passwords.  Put local
connection details in an untracked ``scripts/vm.local`` file (KEY=VALUE
lines) or pass them as environment variables.

Recognized settings:
  JAGUAR_SSH        command prefix for ssh (e.g. ``ssh -o ... user@host``)
                    If unset: ``ssh $JAGUAR_SSH_OPTS $JAGUAR_TARGET``.
  JAGUAR_TARGET     remote target when JAGUAR_SSH is not used.
  JAGUAR_SSH_OPTS   extra options for the default ssh command.
  JAGUAR_SUDO_PASS  password supplied to ``sudo -S`` on the guest.
  PUMA_EXTRAS       local path to Puma 10.1 Extras.rsrc
  PUMA_FONT         local path to Puma 10.1 LucidaGrande.dfont
  PUMA_CLOCK_BUNDLE local path to Puma 10.1 Clock.menu bundle
  PUMA_PREF_PANES   local root of Puma 10.1 PreferencePanes resources
  PUMA_DOCK_RESOURCES local Puma 10.1 Dock.app Resources directory
  FONT_RENDERING_PATCH  set to 0/false to keep Jaguar's native CoreGraphics
                    glyph quantization instead of patching it to Puma's path
  BUILD_DIR         local artifact directory (default: build/deploy)
  BACKUP_DIR        guest backup directory (default: /var/backups)
  WAIT_SSH_TIMEOUT  seconds to wait for the guest to come back (default 180)
"""

from __future__ import annotations

import hashlib
import io
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PUMA_EXTRAS_MD5 = "c8c7af59769b52fd976a246a87e26fe1"
PUMA_FONT_MD5 = "366abb052da001070e6c190d88c1aa77"
PUMA_CLOCK_MD5 = "2ac428a24cce2692e297711210456467"

# Puma Clock.menu is a directory bundle, so it is backed up as a tar and
# installed/reverted by atomically swapping the directory in its parent.
CLOCK_BUNDLE = {
    "key": "ClockMenu",
    "name": "Clock.menu",
    "path": "/System/Library/CoreServices/Menu Extras/Clock.menu",
    "backup": "Clock.menu.jaguar-orig.tar",
    "orig_files": {
        "Contents/Info.plist": "a3deb4965995c52b5307019268215530",
        "Contents/version.plist": "c1845873f4a21b976c1fbc8342e55a7b",
        "Contents/Resources/Clock_Base.tif": "941797c3e8b04018e3979b61c69fa555",
        "Contents/Resources/Clock_BaseWhite.tif": "540fc78ebe10b674e2612c2379ceb84a",
        "Contents/Resources/English.lproj/InfoPlist.strings": "1654f0d2301075670bee29020c3cd010",
        "Contents/Resources/English.lproj/Localizable.strings": "7c390a24935e0dd61135b4a6c5dc1019",
    },
    "final_files": {
        "Contents/Info.plist": "9ee8e535dd64aab26967072bc018eaa6",
        "Contents/PkgInfo": "189f15f054a11445de17ea02b1dc4213",
        "Contents/version.plist": "c0e1f6a282734f9bacf12e7c6f2b93a5",
        "Contents/MacOS/Clock": "6e892ed59ec7b24f9a38afa87392d60f",
        "Contents/Resources/Clock_Base.tif": "941797c3e8b04018e3979b61c69fa555",
        "Contents/Resources/Clock_BaseWhite.tif": "540fc78ebe10b674e2612c2379ceb84a",
        "Contents/Resources/English.lproj/InfoPlist.strings": "08ad6a147a85d2c3e17bb5525243cca1",
        "Contents/Resources/English.lproj/Localizable.strings": "1d10fdcd9051ec32e843c769ede4ad24",
    },
}

# Jaguar's Dock.app keeps its executable and resources, but its background
# drawing calls are redirected to a Puma-style CGPattern painter and Puma's
# PDF-derived PNG textures are added.  Puma's original Dock could not run on
# Jaguar (it needs 10.1-only private HIServices symbols), so the whole bundle
# is backed up as a tar and installed/reverted by directory swap like Clock.
DOCK_BUNDLE = {
    "key": "Dock",
    "name": "Dock.app",
    "path": "/System/Library/CoreServices/Dock.app",
    "backup": "Dock.app.jaguar-orig.tar",
    "orig_binary": "bd6348ff2a35841d54325cf00381e7af",
    "orig_files": {
        "Contents/Info.plist": "224aec5f2af18525cb70f2bbaf764a07",
        "Contents/MacOS/Dock": "bd6348ff2a35841d54325cf00381e7af",
        "Contents/PkgInfo": "aacffba7844db98f860ee99573d57fdc",
        "Contents/Resources/Dock.icns": "9b9eb319002bc8dbeb71d6abc2fb147d",
        "Contents/Resources/dockling.icns": "382fe2ae2a1a17990afebbaa37a16cc2",
        "Contents/Resources/English.lproj/default.plist": "4a293f2cd8ec171ddaec4f6eec92a0be",
        "Contents/Resources/English.lproj/DockMenus.plist": "de7718ecbd4190bdfee61dd9b45a3627",
        "Contents/Resources/English.lproj/InfoPlist.strings": "2ff4d5ac38285cc436b035f56a413623",
        "Contents/Resources/finder.png": "646d8d4f3381afd63b081c63ee5aff62",
        "Contents/Resources/notfound.png": "20c052a1693df65c278984d03956ef1d",
        "Contents/Resources/poof.png": "7760262ca69d8c70ace070496b8caf9e",
        "Contents/Resources/resizecursor.png": "253ded134c316de4238f27a84796ac0c",
        "Contents/Resources/resizecursorv.png": "374768d67524e914324cb4ead56d6ce8",
        "Contents/Resources/trashempty.png": "4fbfb3e18c43a974f626e178ac0d19e5",
        "Contents/Resources/trashfull.png": "87ab80192ed03f1d8b670264df2585ba",
        "Contents/Resources/url.png": "aaac240140ac228fa79b8607071bfc55",
        "Contents/version.plist": "637a207b8178ce92849e11da7f48d839",
    },
    "final_files": {
        "Contents/Info.plist": "224aec5f2af18525cb70f2bbaf764a07",
        "Contents/MacOS/Dock": "324c8723fa74a19b9671ec537ba83441",
        "Contents/PkgInfo": "aacffba7844db98f860ee99573d57fdc",
        "Contents/Resources/Dock.icns": "9b9eb319002bc8dbeb71d6abc2fb147d",
        "Contents/Resources/dockling.icns": "382fe2ae2a1a17990afebbaa37a16cc2",
        "Contents/Resources/English.lproj/default.plist": "4a293f2cd8ec171ddaec4f6eec92a0be",
        "Contents/Resources/English.lproj/DockMenus.plist": "de7718ecbd4190bdfee61dd9b45a3627",
        "Contents/Resources/English.lproj/InfoPlist.strings": "2ff4d5ac38285cc436b035f56a413623",
        "Contents/Resources/finder.png": "646d8d4f3381afd63b081c63ee5aff62",
        "Contents/Resources/left.png": "7557821773042fb4025b68d3a195fef4",
        "Contents/Resources/middle.png": "62468db88b1b46702a7fd7b2e8a6167c",
        "Contents/Resources/notfound.png": "20c052a1693df65c278984d03956ef1d",
        "Contents/Resources/poof.png": "7760262ca69d8c70ace070496b8caf9e",
        "Contents/Resources/resizecursor.png": "253ded134c316de4238f27a84796ac0c",
        "Contents/Resources/resizecursorv.png": "374768d67524e914324cb4ead56d6ce8",
        "Contents/Resources/right.png": "0360b94462cbb660e47b0b30c4011895",
        "Contents/Resources/trashempty.png": "4fbfb3e18c43a974f626e178ac0d19e5",
        "Contents/Resources/trashfull.png": "87ab80192ed03f1d8b670264df2585ba",
        "Contents/Resources/url.png": "aaac240140ac228fa79b8607071bfc55",
        "Contents/version.plist": "637a207b8178ce92849e11da7f48d839",
    },
}

TARGETS = [
    {
        "key": "HIToolbox",
        "name": "HIToolbox",
        "path": "/System/Library/Frameworks/Carbon.framework/Versions/A/Frameworks/HIToolbox.framework/Versions/A/HIToolbox",
        "backup": "HIToolbox.jaguar-orig",
        "mode": "755",
        "orig_md5": "41507d933ed53beca1bf28f9e58eb3f8",
        "final_md5": "a83cafd5a0893d22474527d0427452fa",
    },
    {
        "key": "Extras",
        "name": "Extras.rsrc",
        "path": "/System/Library/Frameworks/Carbon.framework/Versions/A/Frameworks/HIToolbox.framework/Versions/A/Resources/Extras.rsrc",
        "backup": "Extras.rsrc.jaguar-orig",
        "mode": "644",
        "orig_md5": "815f42941f1ab09b4602d277584fb4fa",
        "final_md5": "e1f880c0fcd885c71327bfc34fc6cd89",
    },
    {
        "key": "HIServices",
        "name": "HIServices",
        "path": "/System/Library/Frameworks/ApplicationServices.framework/Versions/A/Frameworks/HIServices.framework/Versions/A/HIServices",
        "backup": "HIServices.jaguar-orig",
        "mode": "755",
        "orig_md5": "4ff351686ba5370626a32d45c54e1b31",
        "final_md5": "298661ae0dca5ce5a9afcf1d09566816",
    },
    {
        "key": "CoreGraphics",
        "name": "CoreGraphics",
        "path": "/System/Library/Frameworks/ApplicationServices.framework/Versions/A/Frameworks/CoreGraphics.framework/Versions/A/CoreGraphics",
        "backup": "CoreGraphics.jaguar-orig",
        "mode": "755",
        "orig_md5": "3f1cdac45fe22f5bbf323938aa1b81e4",
        "final_md5": "d1c018291f938dc5c6ac6eaca1a62f33",
    },
    {
        "key": "LucidaGrande",
        "name": "LucidaGrande.dfont",
        "path": "/System/Library/Fonts/LucidaGrande.dfont",
        "backup": "LucidaGrande.dfont.jaguar-orig",
        "mode": "644",
        "orig_md5": "58efe5f45290436b94780794d37eb04b",
        "final_md5": "366abb052da001070e6c190d88c1aa77",
    },
    {
        "key": "PrefIconDesktop",
        "name": "DesktopPictures.tiff",
        "path": "/System/Library/PreferencePanes/DesktopPictures.prefPane/Contents/Resources/DesktopPictures.tiff",
        "backup": "DesktopPictures.tiff.jaguar-orig",
        "mode": "644",
        "orig_md5": "075fc2da8b6980e66bfd58c186b41fa7",
        "final_md5": "9b1f88360609981fa2c20bc8b84c4406",
        "puma_rel": "DesktopPictures.prefPane/Contents/Resources/DesktopPictures.tiff",
    },
    {
        "key": "PrefIconKeyboard",
        "name": "Keyboard.tiff",
        "path": "/System/Library/PreferencePanes/Keyboard.prefPane/Contents/Resources/Keyboard.tiff",
        "backup": "Keyboard.tiff.jaguar-orig",
        "mode": "644",
        "orig_md5": "a8204430b6ff0f0501c62e0772fe37a8",
        "final_md5": "316c01ffd63318661b3128425f7baf0b",
        "puma_rel": "Keyboard.prefPane/Contents/Resources/Keyboard.tiff",
    },
    {
        "key": "PrefIconMouse",
        "name": "Mouse.tiff",
        "path": "/System/Library/PreferencePanes/Mouse.prefPane/Contents/Resources/Mouse.tiff",
        "backup": "Mouse.tiff.jaguar-orig",
        "mode": "644",
        "orig_md5": "79b657c893e73d59eed84d1b3dc82e89",
        "final_md5": "dbb3c195cab4774b4e012b2d4aa2ca6c",
        "puma_rel": "Mouse.prefPane/Contents/Resources/Mouse.tiff",
    },
    {
        "key": "PrefIconUniversalAccess",
        "name": "UniversalAccessPref.tiff",
        "path": "/System/Library/PreferencePanes/UniversalAccessPref.prefPane/Contents/Resources/UniversalAccessPref.tiff",
        "backup": "UniversalAccessPref.tiff.jaguar-orig",
        "mode": "644",
        "orig_md5": "a4aaef7c070a0ecdd624762f6dde7ca6",
        "final_md5": "32c74df182c7e224c5dd670d68095e3e",
        "puma_rel": "UniversalAccessPref.prefPane/Contents/Resources/UniversalAccessPref.tiff",
    },
]

FONT_CACHES = [
    "/System/Library/Fonts/.coveredCharCache",
    "/System/Library/Fonts/.default.fcache",
    "/Library/Fonts/.default.fcache",
]


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def md5_file(path: str | os.PathLike[str]) -> str:
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_config(path: str | os.PathLike[str] | None = None) -> dict[str, str]:
    cfg: dict[str, str] = {}
    cfg_path = Path(path) if path else ROOT / "scripts" / "vm.local"
    if cfg_path.exists():
        for raw in cfg_path.read_text().splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            cfg[key] = val
    for key in (
        "JAGUAR_SSH",
        "JAGUAR_TARGET",
        "JAGUAR_SSH_OPTS",
        "JAGUAR_SUDO_PASS",
        "PUMA_EXTRAS",
        "PUMA_FONT",
        "PUMA_CLOCK_BUNDLE",
        "PUMA_PREF_PANES",
        "PUMA_DOCK_RESOURCES",
        "FONT_RENDERING_PATCH",
        "BUILD_DIR",
        "BACKUP_DIR",
        "WAIT_SSH_TIMEOUT",
    ):
        if key in os.environ:
            cfg[key] = os.environ[key]
    cfg.setdefault("FONT_RENDERING_PATCH", "1")
    cfg.setdefault("BUILD_DIR", str(ROOT / "build" / "deploy"))
    cfg.setdefault("BACKUP_DIR", "/var/backups")
    cfg.setdefault("WAIT_SSH_TIMEOUT", "180")
    cfg.setdefault("JAGUAR_SSH_OPTS", "")
    cfg.setdefault("JAGUAR_SUDO_PASS", "")
    return cfg


def font_rendering_patch_enabled(cfg: dict[str, str]) -> bool:
    value = str(cfg.get("FONT_RENDERING_PATCH", "1")).strip().lower()
    return value not in ("0", "false", "no", "off", "disabled")


def target_final_md5(t: dict[str, str], cfg: dict[str, str] | None = None) -> str:
    """Expected installed MD5 for a target in the current deploy mode."""
    if t.get("key") == "CoreGraphics" and cfg is not None:
        if not font_rendering_patch_enabled(cfg):
            return t["orig_md5"]
    return t["final_md5"]


def validate_remote_config(cfg: dict[str, str]) -> None:
    """Fail before touching the guest if required connection settings are absent."""
    missing: list[str] = []
    if not cfg.get("JAGUAR_SSH") and not cfg.get("JAGUAR_TARGET"):
        missing.append("JAGUAR_SSH or JAGUAR_TARGET")
    if not cfg.get("JAGUAR_SUDO_PASS"):
        missing.append("JAGUAR_SUDO_PASS")
    if missing:
        raise SystemExit(
            "Missing required remote configuration: "
            + ", ".join(missing)
            + ".\nSet these in scripts/vm.local or via environment variables; "
            "see scripts/deploylib.py for recognized keys."
        )


def validate_deploy_assets(cfg: dict[str, str]) -> None:
    """Fail before contacting the guest if required Puma asset paths are absent."""
    missing: list[str] = []
    for key in (
        "PUMA_EXTRAS",
        "PUMA_FONT",
        "PUMA_CLOCK_BUNDLE",
        "PUMA_PREF_PANES",
        "PUMA_DOCK_RESOURCES",
    ):
        if not cfg.get(key):
            missing.append(key)
    if missing:
        raise SystemExit(
            "Missing required Puma asset configuration: "
            + ", ".join(missing)
            + ".\nSet these in scripts/vm.local or via environment variables; "
            "see scripts/deploylib.py for recognized keys."
        )
    path_checks = (
        ("PUMA_EXTRAS", "file"),
        ("PUMA_FONT", "file"),
        ("PUMA_CLOCK_BUNDLE", "dir"),
        ("PUMA_PREF_PANES", "dir"),
        ("PUMA_DOCK_RESOURCES", "dir"),
    )
    for key, kind in path_checks:
        p = Path(cfg[key])
        if kind == "file" and not p.is_file():
            raise SystemExit(f"{key} does not point to a file: {p}")
        if kind == "dir" and not p.is_dir():
            raise SystemExit(f"{key} does not point to a directory: {p}")


class Remote:
    def __init__(self, cfg: dict[str, str], config_path: str | None = None):
        self.cfg = cfg
        self.config_path = config_path
        if cfg.get("JAGUAR_SSH"):
            self.ssh_prefix = shlex.split(cfg["JAGUAR_SSH"])
        else:
            target = cfg.get("JAGUAR_TARGET")
            if not target:
                raise SystemExit(
                    "No SSH target configured. Set JAGUAR_SSH or JAGUAR_TARGET "
                    "in scripts/vm.local or the environment."
                )
            self.ssh_prefix = ["ssh", *shlex.split(cfg.get("JAGUAR_SSH_OPTS", "")), target]
        first = self.ssh_prefix[0] if self.ssh_prefix else ""
        if "/" in first:
            helper = Path(first).expanduser()
            if not helper.is_file():
                raise SystemExit(f"Configured SSH command does not exist: {helper}")
            if not os.access(helper, os.X_OK):
                raise SystemExit(f"Configured SSH command is not executable: {helper}")
        self.sudo_pass = cfg.get("JAGUAR_SUDO_PASS", "")
        # Helpers using `sshpass -e` read SSHPASS from the environment.  Avoid
        # requiring callers to export it separately when JAGUAR_SUDO_PASS is
        # already configured locally.
        self.env = os.environ.copy()
        if not self.env.get("SSHPASS") and self.sudo_pass:
            self.env["SSHPASS"] = self.sudo_pass

    def run(
        self,
        remote_cmd: str,
        *,
        data: bytes | None = None,
        timeout: int | None = None,
    ) -> subprocess.CompletedProcess[bytes]:
        # The Jaguar VM's old sshd occasionally rejects a rapid new connection
        # with "Permission denied" before the command runs; retry auth-only
        # failures briefly so multi-command deploys are reliable.
        for attempt in range(3):
            proc = subprocess.run(
                [*self.ssh_prefix, remote_cmd],
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout,
                env=self.env,
            )
            if (
                proc.returncode == 255
                and b"Permission denied" in proc.stderr
                and attempt < 2
            ):
                time.sleep(1.5)
                continue
            return proc
        return proc

    def check(self, remote_cmd: str, *, data: bytes | None = None, timeout: int | None = None) -> bytes:
        proc = self.run(remote_cmd, data=data, timeout=timeout)
        if proc.returncode != 0:
            sys.stderr.write(f"Remote command failed (rc={proc.returncode}): {remote_cmd}\n")
            sys.stderr.write(proc.stderr.decode("utf-8", "replace"))
            raise SystemExit(proc.returncode or 1)
        return proc.stdout

    def run_sh(self, script: str, *, timeout: int | None = None) -> bytes:
        """Run a POSIX sh script on the guest via stdin (avoids tcsh syntax)."""
        return self.check("sh", data=script.encode(), timeout=timeout)

    def sudo_sh(self, script: str, *, timeout: int | None = None) -> bytes:
        """Run a shell script as root on the guest.

        ``sudo -K`` avoids a cached ticket swallowing the first line of the
        script when ``sudo -S`` does not prompt; sudo then reads the password
        line from stdin and sh reads the rest of the script from the same pipe.
        """
        payload = (self.sudo_pass + "\n" + script).encode()
        return self.check("sudo -K; sudo -S sh", data=payload, timeout=timeout)

    def wait_up(self) -> None:
        timeout = int(self.cfg.get("WAIT_SSH_TIMEOUT", "180"))
        deadline = time.time() + timeout
        last_err = b""
        time.sleep(2)
        while time.time() < deadline:
            try:
                proc = self.run("echo UP", timeout=6)
                if proc.returncode == 0 and b"UP" in proc.stdout:
                    return
                last_err = proc.stderr
            except subprocess.TimeoutExpired:
                pass
            time.sleep(2)
        raise SystemExit(
            f"Guest did not come back within {timeout}s. Last SSH error:\n"
            + last_err.decode("utf-8", "replace")
        )

    def reboot_and_wait(self) -> None:
        # Connection may drop before the command returns; that is expected.
        payload = (self.sudo_pass + "\nsync\n/sbin/shutdown -r now\n").encode()
        try:
            self.run("sudo -K; sudo -S sh", data=payload, timeout=15)
        except subprocess.TimeoutExpired:
            pass
        print("Waiting for guest to reboot...")
        self.wait_up()
        print("Guest is back up.")

    def fetch_pristine_originals(self, dest_dir: Path) -> None:
        """Fetch backup-or-current originals from the guest into dest_dir."""
        fetch_dir = "/tmp/puma-on-jaguar-fetch"
        script_lines = [
            "set -e",
            f"rm -rf {fetch_dir}",
            f"mkdir -p {fetch_dir}",
            "chmod 755 " + fetch_dir,
        ]
        backup_dir = self.cfg.get("BACKUP_DIR", "/var/backups")
        for t in TARGETS:
            bpath = f"{backup_dir}/{t['backup']}"
            tpath = t["path"]
            script_lines += [
                f"if [ -f '{bpath}' ]; then src='{bpath}'; else src='{tpath}'; fi",
                f"cp \"$src\" '{fetch_dir}/{t['key']}'",
                f"chmod 644 '{fetch_dir}/{t['key']}'",
            ]
        self.sudo_sh("\n".join(script_lines) + "\n")
        try:
            tar_bytes = self.check(f"tar -C {fetch_dir} -cf - .")
            dest_dir.mkdir(parents=True, exist_ok=True)
            with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:") as tf:
                for member in tf.getmembers():
                    name = Path(member.name).name
                    if not name or name in (".", ".."):
                        continue
                    src = tf.extractfile(member)
                    if src is None:
                        continue
                    out = dest_dir / name
                    out.write_bytes(src.read())
        finally:
            self.sudo_sh(f"rm -rf {fetch_dir}\n")
        for t in TARGETS:
            path = dest_dir / t["key"]
            if not path.exists():
                raise SystemExit(f"Missing fetched original {path}")
            got = md5_file(path)
            if got != t["orig_md5"]:
                raise SystemExit(
                    f"Guest original for {t['name']} has MD5 {got}, expected "
                    f"{t['orig_md5']}.  Is the guest already patched without a backup?"
                )

        # Fetch the pristine Jaguar Dock.app from its tar backup (or from the
        # installed bundle if it has not been backed up yet).
        db = DOCK_BUNDLE
        dock_fetch = "/tmp/puma-on-jaguar-fetch-dock"
        backup_dir = self.cfg.get("BACKUP_DIR", "/var/backups")
        dock_script = "\n".join(
            [
                "set -e",
                f"rm -rf {dock_fetch}",
                f"mkdir -p {dock_fetch}",
                "chmod 755 " + dock_fetch,
                f"B='{backup_dir}/{db['backup']}'",
                f"T='{db['path']}'",
                "if [ -f \"$B\" ]; then tar -xf \"$B\" -C "
                + dock_fetch
                + "; else cp -R \"$T\" "
                + dock_fetch
                + "/Dock.app; fi",
                f"tar -C {dock_fetch} -cf - Dock.app",
            ]
        ) + "\n"
        try:
            dock_tar = self.sudo_sh(dock_script)
        finally:
            self.sudo_sh(f"rm -rf {dock_fetch}\n")
        dock_dir = dest_dir / DOCK_BUNDLE["key"]
        if dock_dir.exists():
            shutil.rmtree(dock_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(dock_tar), mode="r:") as tf:
            for member in tf.getmembers():
                name = member.name.lstrip("./")
                if not name.startswith("Dock.app") or name == "Dock.app":
                    continue
                rel = name[len("Dock.app/") :]
                if not rel:
                    continue
                out = dock_dir / rel
                if member.isdir():
                    out.mkdir(parents=True, exist_ok=True)
                elif member.isfile():
                    out.parent.mkdir(parents=True, exist_ok=True)
                    src = tf.extractfile(member)
                    if src is None:
                        continue
                    out.write_bytes(src.read())
                    out.chmod(member.mode & 0o777)
        if not dock_dir.is_dir():
            raise SystemExit("Missing fetched original Dock.app")
        for rel, expected in db["orig_files"].items():
            path = dock_dir / rel
            if not path.is_file():
                raise SystemExit(f"Missing fetched original Dock.app/{rel}")
            got = md5_file(path)
            if got != expected:
                raise SystemExit(
                    f"Guest original for Dock.app/{rel} has MD5 {got}, expected "
                    f"{expected}.  Is the guest already patched without a backup?"
                )

    def verify_installed(
        self, which: str, cfg: dict[str, str] | None = None
    ) -> None:
        lines = ["set -e"]
        for t in TARGETS:
            if which == "orig":
                expected = t["orig_md5"]
            elif cfg is not None:
                expected = target_final_md5(t, cfg)
            else:
                expected = t["final_md5"]
            lines.append(
                f"got=$(md5 -q '{t['path']}'); "
                f"[ \"$got\" = '{expected}' ] || "
                f"{{ echo 'MD5 mismatch for {t['name']}: ' \"$got\"; exit 1; }}"
            )
        cb = CLOCK_BUNDLE
        files = cb["orig_files"] if which == "orig" else cb["final_files"]
        lines.append(f"T='{cb['path']}'")
        for rel, expected in files.items():
            lines.append(
                f"got=$(md5 -q \"$T/{rel}\"); "
                f"[ \"$got\" = '{expected}' ] || "
                f"{{ echo 'MD5 mismatch for Clock.menu/{rel}: ' \"$got\"; exit 1; }}"
            )
        if which == "orig":
            lines.append(
                "[ ! -e \"$T/Contents/MacOS/Clock\" ] || "
                "{ echo 'Unexpected Clock executable after revert'; exit 1; }"
            )
        db = DOCK_BUNDLE
        dfiles = db["orig_files"] if which == "orig" else db["final_files"]
        lines.append(f"T='{db['path']}'")
        for rel, expected in dfiles.items():
            lines.append(
                f"got=$(md5 -q \"$T/{rel}\"); "
                f"[ \"$got\" = '{expected}' ] || "
                f"{{ echo 'MD5 mismatch for Dock.app/{rel}: ' \"$got\"; exit 1; }}"
            )
        if which == "orig":
            for extra in ("left.png", "middle.png", "right.png"):
                lines.append(
                    f"[ ! -e \"$T/Contents/Resources/{extra}\" ] || "
                    f"{{ echo 'Unexpected Dock.app/Contents/Resources/{extra} after revert'; exit 1; }}"
                )
        lines.append("echo OK")
        out = self.sudo_sh("\n".join(lines) + "\n")
        if b"OK" not in out:
            raise SystemExit("Remote verification did not report OK")


def upload_stage(
    remote: Remote, stage_dir: Path, cfg: dict[str, str] | None = None
) -> None:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tf:
        for t in TARGETS:
            p = stage_dir / t["key"]
            data = p.read_bytes()
            info = tarfile.TarInfo(t["key"])
            info.size = len(data)
            info.mode = 0o644
            tf.addfile(info, io.BytesIO(data))
        cb = CLOCK_BUNDLE
        bundle_dir = stage_dir / cb["key"]
        if not bundle_dir.is_dir():
            raise SystemExit(f"Missing staged bundle directory {bundle_dir}")
        root_info = tarfile.TarInfo(cb["key"])
        root_info.type = tarfile.DIRTYPE
        root_info.mode = 0o755
        tf.addfile(root_info)
        for dirpath, dirnames, filenames in os.walk(bundle_dir):
            dirnames.sort()
            filenames.sort()
            for d in dirnames:
                p = Path(dirpath) / d
                info = tarfile.TarInfo(p.relative_to(stage_dir).as_posix())
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                tf.addfile(info)
            for f in filenames:
                p = Path(dirpath) / f
                rel = p.relative_to(stage_dir).as_posix()
                data = p.read_bytes()
                info = tarfile.TarInfo(rel)
                info.size = len(data)
                info.mode = 0o755 if rel.endswith("/MacOS/Clock") else 0o644
                tf.addfile(info, io.BytesIO(data))
        db = DOCK_BUNDLE
        bundle_dir = stage_dir / db["key"]
        if not bundle_dir.is_dir():
            raise SystemExit(f"Missing staged bundle directory {bundle_dir}")
        root_info = tarfile.TarInfo(db["key"])
        root_info.type = tarfile.DIRTYPE
        root_info.mode = 0o755
        tf.addfile(root_info)
        for dirpath, dirnames, filenames in os.walk(bundle_dir):
            dirnames.sort()
            filenames.sort()
            for d in dirnames:
                p = Path(dirpath) / d
                info = tarfile.TarInfo(p.relative_to(stage_dir).as_posix())
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                tf.addfile(info)
            for f in filenames:
                p = Path(dirpath) / f
                rel = p.relative_to(stage_dir).as_posix()
                data = p.read_bytes()
                info = tarfile.TarInfo(rel)
                info.size = len(data)
                info.mode = 0o755 if rel.endswith("/MacOS/Dock") else 0o644
                tf.addfile(info, io.BytesIO(data))
    remote_stage = "/tmp/puma-on-jaguar-stage"
    remote.check(f"rm -rf {remote_stage}")
    remote.check(f"mkdir -p {remote_stage}")
    remote.check(f"tar -C {remote_stage} -xf -", data=buf.getvalue())
    remote_stage_check = []
    for t in TARGETS:
        expected = target_final_md5(t, cfg) if cfg is not None else t["final_md5"]
        remote_stage_check.append(
            f"got=$(md5 -q '{remote_stage}/{t['key']}'); "
            f"[ \"$got\" = '{expected}' ] || "
            f"{{ echo 'Staged MD5 mismatch for {t['name']}'; exit 1; }}"
        )
    cb = CLOCK_BUNDLE
    for rel, expected in cb["final_files"].items():
        remote_stage_check.append(
            f"got=$(md5 -q '{remote_stage}/{cb['key']}/{rel}'); "
            f"[ \"$got\" = '{expected}' ] || "
            f"{{ echo 'Staged MD5 mismatch for Clock.menu/{rel}'; exit 1; }}"
        )
    db = DOCK_BUNDLE
    for rel, expected in db["final_files"].items():
        remote_stage_check.append(
            f"got=$(md5 -q '{remote_stage}/{db['key']}/{rel}'); "
            f"[ \"$got\" = '{expected}' ] || "
            f"{{ echo 'Staged MD5 mismatch for Dock.app/{rel}'; exit 1; }}"
        )
    remote.run_sh("\n".join(["set -e", *remote_stage_check]) + "\n")


def print_version_banner(action: str) -> None:
    print(f"Puma-on-Jaguar {action}")
