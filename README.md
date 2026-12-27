# Puma-on-Jaguar

Bring the Mac OS X 10.1 **Puma** Aqua appearance to Mac OS X 10.2
**Jaguar**, while keeping Jaguar's Quartz Extreme accelerated graphics.

The approach is to reuse the original Puma 10.1 system resources and
binaries (native artwork, colors, fonts, shadows) instead of repainting
anything by hand.

## Status

Working patches now cover:

- Puma `pxm#` artwork merged into Jaguar `Extras.rsrc`
- Puma text-shadow styles in `HIServices`
- Puma `LucidaGrande.dfont` and unquantized CoreGraphics glyph rendering
- Puma slider/scrollbar thumb geometry and scrollbar thumb frame/tile phases
  in `HIToolbox`

Remaining polish items (window title/menu text pixel shifts, small tone
differences, animated controls validation, Dock/menu-bar bottom edge) are
tracked in [`docs/PORTING-LOG.md`](docs/PORTING-LOG.md).

## Deploy / revert

Host-side scripts build patched artifacts from pristine Jaguar originals
and install them atomically on a Jaguar VM, or restore the pristine files:

```sh
SSHPASS=... python3 scripts/deploy.py       # build, install, reboot, verify
SSHPASS=... python3 scripts/deploy.py --no-reboot
SSHPASS=... python3 scripts/revert.py       # restore backups, reboot, verify
```

Connection settings and local paths live in an **untracked**
`scripts/vm.local` file (or environment variables); no VM credentials or
addresses are committed.  See `scripts/deploylib.py` for the recognized
settings (`JAGUAR_SSH` or `JAGUAR_TARGET`/`JAGUAR_SSH_OPTS`,
`JAGUAR_SUDO_PASS`, `PUMA_EXTRAS`, `PUMA_FONT`).  If `JAGUAR_SSH` is not
set, the scripts call `ssh` directly; for password auth one can point
`JAGUAR_SSH` at a local helper such as `sshpass -e ssh ... user@host`.

Original Jaguar files are backed up on the guest under `/var/backups/`
(`*.jaguar-orig`).  `revert.py` restores them and restores the original
font cache names.  System files are always installed via a temp file in
the same directory followed by atomic `mv`.

## Layout

- `tools/` — resource decoding/merging and native binary patch builders
- `scripts/` — Carbon test UI, deploy/revert helpers
- `docs/PORTING-LOG.md` — running engineering log
