# Puma-on-Jaguar

Bring the Mac OS X 10.1 **Puma** Aqua appearance to Mac OS X 10.2
**Jaguar**, while keeping Jaguar's Quartz Extreme accelerated graphics.

The approach is to reuse the original Puma 10.1 system resources and
binaries (native artwork, colors, fonts, shadows) instead of repainting
anything by hand.

![Puma-themed Mac OS X 10.2 Jaguar desktop with Finder, About This Mac, System Preferences and an Aqua controls window](docs/images/puma-on-jaguar.png)

## Status

Working patches now cover:

- Puma `pxm#` artwork merged into Jaguar `Extras.rsrc`
- Puma text-shadow styles in `HIServices`
- Puma `LucidaGrande.dfont` and unquantized CoreGraphics glyph rendering
- Puma slider/scrollbar thumb geometry and scrollbar thumb frame/tile phases
  in `HIToolbox`
- Puma `Clock.menu` (with class-name compatibility edits) for the menu-bar
  date and its soft shadow
- Puma 10.1 preference-pane icons for Desktop, Keyboard, Mouse and
  Universal Access (invalidating System Preferences' icon cache)
- Puma-style Dock background (Puma's PDF-derived pinstripe/edge patterns
  drawn by a code cave in Jaguar's Dock, keeping Jaguar's Dock features)

Remaining polish items (window title/menu text pixel shifts, small tone
differences, animated controls validation, menu-bar bottom edge, Dock window
1 px geometry shift) are tracked in [`docs/PORTING-LOG.md`](docs/PORTING-LOG.md).

For a readable explanation of how all of this works — resource forks, binary
patches, code caves and compatibility shims — see
[`docs/THEMING-GUIDE.md`](docs/THEMING-GUIDE.md).

## Deploy / revert

Host-side scripts build patched artifacts from pristine Jaguar originals
and install them atomically on a Jaguar VM, or restore the pristine files:

```sh
python3 scripts/deploy.py       # build, install, reboot, verify
python3 scripts/deploy.py --no-reboot
python3 scripts/deploy.py --no-font-rendering-patch
python3 scripts/revert.py       # restore backups, reboot, verify
```

`--no-font-rendering-patch` (or `FONT_RENDERING_PATCH=0`) keeps Jaguar's
native CoreGraphics glyph rendering instead of applying the Puma
unquantized-glyph patch.  It only skips the CoreGraphics font-rendering patch;
Puma's font and the Puma text shadows from `HIServices` are still deployed.
Use `--font-rendering-patch` to force the patch on if `FONT_RENDERING_PATCH=0`
is set in the config/environment.

Every script supports `--help` with its full usage, prerequisites, and
examples:

```sh
python3 scripts/deploy.py --help
python3 scripts/revert.py --help
python3 tools/build_extras.py --help
python3 tools/patch_dock.py --help
```

The individual tools in `tools/` are deterministic offline builders used by
`deploy.py`; each explains its expected pristine input MD5s and output path
when run with `--help`.

Connection settings and local paths live in an **untracked**
`scripts/vm.local` file (or environment variables); no VM credentials,
addresses, helper scripts, or extracted Apple resources are committed.  See
`scripts/deploylib.py` for the recognized settings (`JAGUAR_SSH` or
`JAGUAR_TARGET`/`JAGUAR_SSH_OPTS`, `JAGUAR_SUDO_PASS`, `PUMA_EXTRAS`,
`PUMA_FONT`, `PUMA_CLOCK_BUNDLE`, `PUMA_PREF_PANES`,
`PUMA_DOCK_RESOURCES`).  If `JAGUAR_SSH` is not set, the scripts call `ssh`
directly; for password auth one can point `JAGUAR_SSH` at a local helper such
as `sshpass -e ssh ... user@host`.  When `JAGUAR_SUDO_PASS` is configured,
the scripts also supply it as `SSHPASS` for `sshpass -e` helpers.

Keep local helper scripts and Puma asset copies in ignored paths (for example
`scripts/*.local` and `work/puma/`) so host `/tmp` cleanup or a host reboot
does not remove them.  `deploy.py` and `revert.py` validate all required
connection and Puma-asset settings up front and exit with a clear message
before running any patch tools or contacting the guest if something is
missing.

Original Jaguar files are backed up on the guest under `/var/backups/`
(`*.jaguar-orig`; the Clock.menu and Dock.app bundles are backed up as
`Clock.menu.jaguar-orig.tar` and `Dock.app.jaguar-orig.tar`).  `revert.py`
restores them and restores the original font/preference cache names.  System
files are always installed via a temp file in the same directory followed by
atomic `mv`; bundles are staged next to their destination and swapped in.

## Layout

- `tools/` — resource decoding/merging and native binary patch builders
- `scripts/` — Carbon test UI, deploy/revert helpers
- `docs/PORTING-LOG.md` — running engineering log
- `docs/THEMING-GUIDE.md` — readable guide to the theming/patching approach

---

*AI assistance: development, binary patching, and documentation were done
collaboratively with DeepSeek V4.1 Flash (OpenCode).*
