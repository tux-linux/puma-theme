# Puma-on-Jaguar

Bring the Mac OS X 10.1 **Puma** Aqua appearance to Mac OS X 10.2
**Jaguar** and 10.4 **Tiger**, while keeping Quartz Extreme accelerated
graphics.

The approach is to reuse the original Puma 10.1 system resources and
binaries (native artwork, colors, fonts, shadows) instead of repainting
anything by hand.

![Puma-themed Mac OS X 10.2 Jaguar desktop with Finder, About This Mac, System Preferences and an Aqua controls window](docs/images/puma-on-jaguar.png)

## Status

### Jaguar 10.2
Working patches cover:

- Puma `pxm#` artwork merged into Jaguar `Extras.rsrc`
- Puma text-shadow styles in `HIServices`
- Puma `LucidaGrande.dfont` and unquantized CoreGraphics glyph rendering
  (can be disabled at deploy time)
- Puma slider/scrollbar thumb geometry and scrollbar thumb frame/tile phases
  in `HIToolbox`
- Puma `Clock.menu` (with class-name compatibility edits) for the menu-bar
  date and its soft shadow
- Puma 10.1 preference-pane icons for Desktop, Keyboard, Mouse and
  Universal Access (invalidating System Preferences' icon cache)
- Puma-style Dock background (Puma's PDF-derived pinstripe/edge patterns
  drawn by a code cave in Jaguar's Dock, keeping Jaguar's Dock features)
- Puma Finder toolbar: Puma's Back arrow PICTs, Puma's `toolbar.plist` (no
  Forward/Search default items), and the Puma black-monitor Computer icon
- Puma Cocoa push-button text shadows restored in AppKit (`NSButtonCell`
  title drawing), covering AquaTerm preferences, Mail setup dialogs and all
  standard Cocoa push buttons/checkbox titles

### Tiger 10.4 (in progress)
Working patches cover:

- Tiger-specific Puma `Extras.rsrc` merge: titlebar/endcap remaps, live
  large/small window buttons, matching control resources, and 16x22 symmetric
  Puma root-menu caps (exact Puma rounded corners, no Tiger glossy bit)
- Tiger `HIToolbox` menu-bar patch: skips the per-title background tile that
  caused vertical lines between menu labels, and draws Puma's soft drop shadow
  around every title (including the bold application name) via a scoped
  CoreGraphics shadow cave
- Puma's `LucidaGrande.dfont` sfnt resources with Tiger `OS/2`/`gasp` tables
  injected so Tiger ATS accepts the Puma font instead of falling back to
  Helvetica
- Puma pinstripes under Tiger's Spotlight menu-bar item (replacing the glossy
  Aqua `MDSearchWidget_Normal-1/-6.tiff` capsule with the Puma menu-bar rows
  while preserving the Spotlight icon)
- Puma `Clock.menu` (with class-name compatibility edits) for the menu-bar
  date/clock and its soft shadow

Still to port to Tiger: full menu-bar glyph-rasterization parity (Tiger
CoreGraphics/ATS still renders small text slightly heavier than Puma 10.1),
HIToolbox slider/scrollbar geometry and track phases, Dock background,
preference icons, and the CoreGraphics text-rendering toggle.

Remaining polish items and the chronological porting log are in
[`docs/PORTING-LOG.md`](docs/PORTING-LOG.md).  For a readable explanation of
how the theming works — resource forks, binary patches, code caves and
compatibility shims — see [`docs/THEMING-GUIDE.md`](docs/THEMING-GUIDE.md).

## Fetch Puma assets

Fetch the required Puma 10.1 resources from a running Puma VM into the
ignored local directory `work/puma/`:

```sh
python3 scripts/fetch_puma.py <puma-ip> <ssh-password>
```

Use `-` as the password to prompt securely (`--user` defaults to `nicolas`,
`--port` to `22`).  The fetcher verifies the Puma Extras.rsrc, font, Clock
binary, Dock PDF patterns, preference icon and Finder resource MD5s before
replacing the local assets.  No environment variables are needed.

## Deploy / revert

Deploy to a Jaguar or Tiger VM whose SSH is reachable on the local network:

```sh
python3 scripts/deploy.py jaguar <jaguar-ip> <ssh-password>   # build, install, reboot, verify
python3 scripts/deploy.py tiger  <tiger-ip>  <ssh-password>
python3 scripts/deploy.py tiger  <tiger-ip>  <ssh-password> --no-reboot
python3 scripts/deploy.py jaguar <jaguar-ip> <ssh-password> --no-font-rendering-patch
python3 scripts/revert.py tiger  <tiger-ip>  <ssh-password>   # restore backups
```

Options: use `-` for the password to prompt securely; `--user` defaults to
`nicolas`, `--port` to `22`.  `--no-font-rendering-patch` skips only the
CoreGraphics glyph-rendering patch on Jaguar (Puma font and HIServices text
shadows stay deployed).

No environment variables are required.  Puma resources are read from the
fetched `work/puma/` directory by default.  Optional advanced overrides can
be provided with `--config PATH` or `TARGET_*`/`PUMA_*` settings; see
`scripts/deploylib.py`.  No VM credentials, addresses, helper scripts, or
extracted Apple resources are committed.

Every script supports `--help` with full usage and examples:

```sh
python3 scripts/fetch_puma.py --help
python3 scripts/deploy.py --help
python3 scripts/revert.py --help
python3 tools/build_extras_tiger.py --help
```

The individual tools in `tools/` are deterministic offline builders used by
`deploy.py`; each explains its expected pristine input MD5s and output path
when run with `--help`.

Original target files are backed up on the guest under `/var/backups/`
(`*.jaguar-orig` / `*.tiger-orig`; Clock.menu and Dock.app are backed up as
tar files).  `revert.py` verifies and restores them, restores original font
and preference cache names, and optionally reboots and verifies pristine
MD5s.  System files are installed via a temp file in the same directory
followed by atomic `mv`; bundles are staged next to their destination and
swapped in.

## Layout

- `tools/` — resource decoding/merging and native binary/font patch builders
- `scripts/` — Puma fetcher, deploy/revert helpers, Carbon test UI
- `docs/PORTING-LOG.md` — running engineering log
- `docs/THEMING-GUIDE.md` — readable guide to the theming/patching approach
- `TODO.md` — tracked follow-up items

---

*AI assistance: development, binary patching, and documentation were done
collaboratively with DeepSeek V4.1 Flash (OpenCode).*
