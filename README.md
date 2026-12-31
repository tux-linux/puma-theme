# Puma-on-Jaguar

Bring the Mac OS X 10.1 **Puma** Aqua appearance to Mac OS X 10.2
**Jaguar** and 10.4 **Tiger**, while keeping Quartz Extreme accelerated
graphics.

The approach is to reuse the original Puma 10.1 system resources and
binaries (native artwork, colors, fonts, shadows) instead of repainting
anything by hand.

### Tiger 10.4

![Puma-themed Mac OS X 10.4 Tiger desktop with Finder, About This Mac, System Preferences and Cocoa Aqua controls including Puma tabs](docs/images/puma-on-tiger.png)

### Jaguar 10.2

![Puma-themed Mac OS X 10.2 Jaguar desktop with Finder, About This Mac, System Preferences and Cocoa Aqua controls including Puma tabs](docs/images/puma-on-jaguar.png)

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

### Tiger 10.4
Working patches cover:

- Tiger-specific Puma `Extras.rsrc` merge: translucent Puma titlebar/endcap
  art, live large/small/smallest window buttons, matching control resources,
  16x22 symmetric Puma root-menu caps, selected menu-title pill and Puma
  pattern brushes (including the About/dialog pinstripe pattern)
- Non-opaque Tiger windows (AppKit `NSSurface`/`NSWindow` plus HIToolbox
  standard Aqua frame path for Carbon toolbar windows) so Puma's translucent
  titlebar art composites over the desktop; Finder/Carbon pinstriped toolbar
  layout with centred toolbar buttons
- Tiger `HIToolbox` menu-bar and Carbon text patches: removes per-title
  background tile lines, adds Puma's soft drop shadow to menu titles
  (including the bold application name) and Carbon push-button text
- Tiger AppKit patches: Puma push-button text shadows (`NSButtonCell` title
  drawing), and Puma/Jaguar-style `NSTabView` tabs (raised overlapping
  foreground/secondary tabs, Puma pane border, tiled fills/caps, label
  position, inactive tab colours and live redraw on key changes)
- Puma pinstripes under Tiger's Spotlight menu-bar item and selected
  status/popup images (preserving the Spotlight icon)
- Puma `Clock.menu` (with class-name compatibility edits) for the menu-bar
  date/clock and its soft shadow
- Puma Finder/Dock icons and the Puma-style pinstriped Dock background
  (`patch_dock_tiger.py` + Puma Dock PDF-derived textures)

Tiger notes and remaining polish: Puma's 10.1 `LucidaGrande.dfont` is
intentionally not deployed on Tiger because it is not fully ATS-compatible
on 10.4.11 (the experimental `tools/build_puma_font_tiger.py` is kept for
investigation only).  Still to port to Tiger: Carbon `Tabs` control
(`HITabbedView`) still renders Tiger's segmented tabs (the Cocoa `NSTabView`
tabs are fixed; see `TODO.md`), HIToolbox slider/scrollbar geometry and
track phases, preference-pane icons, and the CoreGraphics text-rendering
toggle.  Remaining known residuals include stock Tiger text-selection colour
(blue vs Puma grey), slightly heavier Tiger text antialiasing, and minor
border-shadow rounding/clock-spacing differences.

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
- `docs/SCREENSHOT-RECIPE.md` — how to compose the Tiger/Jaguar demo screenshots
- `docs/BUTTON-TYPES.md` — button/control type comparison and the 24 px push-button finding
- `scripts/shotui.m` — compact Cocoa Aqua-controls + Puma-tabs demo window used in screenshots
- `scripts/button-test.m` — button/control type comparison test window
- `TODO.md` — tracked follow-up items

---

*AI assistance: development, binary patching, and documentation were done
collaboratively with DeepSeek V4.1 Flash (OpenCode).*
