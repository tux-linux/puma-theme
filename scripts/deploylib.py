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
        "BUILD_DIR",
        "BACKUP_DIR",
        "WAIT_SSH_TIMEOUT",
    ):
        if key in os.environ:
            cfg[key] = os.environ[key]
    cfg.setdefault("BUILD_DIR", str(ROOT / "build" / "deploy"))
    cfg.setdefault("BACKUP_DIR", "/var/backups")
    cfg.setdefault("WAIT_SSH_TIMEOUT", "180")
    cfg.setdefault("JAGUAR_SSH_OPTS", "")
    cfg.setdefault("JAGUAR_SUDO_PASS", "")
    return cfg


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
        self.sudo_pass = cfg.get("JAGUAR_SUDO_PASS", "")

    def run(
        self,
        remote_cmd: str,
        *,
        data: bytes | None = None,
        timeout: int | None = None,
    ) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            [*self.ssh_prefix, remote_cmd],
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )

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

    def verify_installed(self, which: str) -> None:
        field = "orig_md5" if which == "orig" else "final_md5"
        lines = ["set -e"]
        for t in TARGETS:
            lines.append(
                f"got=$(md5 -q '{t['path']}'); "
                f"[ \"$got\" = '{t[field]}' ] || "
                f"{{ echo 'MD5 mismatch for {t['name']}: ' \"$got\"; exit 1; }}"
            )
        lines.append("echo OK")
        out = self.sudo_sh("\n".join(lines) + "\n")
        if b"OK" not in out:
            raise SystemExit("Remote verification did not report OK")


def upload_stage(remote: Remote, stage_dir: Path) -> None:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tf:
        for t in TARGETS:
            p = stage_dir / t["key"]
            data = p.read_bytes()
            info = tarfile.TarInfo(t["key"])
            info.size = len(data)
            info.mode = 0o644
            tf.addfile(info, io.BytesIO(data))
    remote_stage = "/tmp/puma-on-jaguar-stage"
    remote.check(f"rm -rf {remote_stage}")
    remote.check(f"mkdir -p {remote_stage}")
    remote.check(f"tar -C {remote_stage} -xf -", data=buf.getvalue())
    remote_stage_check = []
    for t in TARGETS:
        remote_stage_check.append(
            f"got=$(md5 -q '{remote_stage}/{t['key']}'); "
            f"[ \"$got\" = '{t['final_md5']}' ] || "
            f"{{ echo 'Staged MD5 mismatch for {t['name']}'; exit 1; }}"
        )
    remote.run_sh("\n".join(["set -e", *remote_stage_check]) + "\n")


def print_version_banner(action: str) -> None:
    print(f"Puma-on-Jaguar {action}")
