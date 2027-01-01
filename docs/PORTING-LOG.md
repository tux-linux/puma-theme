# Puma-on-Jaguar porting log

This is the running, chronological record of the effort to make Mac OS X
10.2 Jaguar (PowerPC, Quartz Extreme) render the Mac OS X 10.1 Puma Aqua
appearance pixel-for-pixel.

It documents what was tried, where, why, and what happened, including dead
ends, so the work does not have to be rediscovered. New entries go at the
end; earlier entries are kept intact and mistakes are corrected explicitly.

> Repository rule: no machine credentials, passwords or local SSH details in
> git. Target machines are referred to by role (`<puma>`, `<jaguar>`).

## Ground rules / constraints

- Use native APIs and Puma's actual system resources/binaries. No hand-painted
  or guessed colors/artwork.
- Keep Jaguar's Quartz Extreme acceleration.
- Reuse the input-emulation tools proven on Puma for automated captures.
- Ask for feedback when a mechanism/scope decision is ambiguous.

## Baseline environment (reconnaissance)

- `<puma>`: Darwin 1.4, Mac OS X 10.1 build 5G64, `cc` GCC 2.95.2,
  `sudo` available. GUI: Finder, Dock, SystemUIServer.
- `<jaguar>`: Darwin 6.0, Mac OS X 10.2 build 6C115, GCC 3.1 (`cc` ->
  `gcc3`), `/Developer` installed, `sudo` available, 1920x1200 display.
  GUI: Finder, Dock, SystemUIServer, loginwindow, WindowServer with
  Quartz Extreme.
- Both default shells are `tcsh`; POSIX snippets are wrapped in `sh <<'EOF'`.
- `screencapture` on Jaguar outputs PDF, so framebuffer grabs use the custom
  `puma-capture` tool (reads the mapped framebuffer directly).
- The host `scp` is incompatible with the old VM `scp`; files are moved via
  `ssh "cat > file"` / `ssh "cat file"`. Persistent SSH `ControlMaster`
  sockets are used to avoid old `sshd` authentication throttling.

## Reference material

- Prior Tiger 10.4 Puma-theme work extracted to a local working directory
  (not in this repo):
  - `README.md` describes merging Puma `Extras.rsrc` pxm# artwork into
    Tiger's `Extras.rsrc` via a ShapeShifter guiKit, plus a separate
    `HIServices` patch for Puma's gray text shadows.
  - `pumatheme/pxm.py` decodes/encodes 32-bit `pxm#` resources, transplants
    Puma pixels into Tiger slots preserving the target state count/layout,
    and crops/remaps window buttons.
  - `pumatheme/rsrc.py` is a byte-exact flat resource-fork reader/writer.
  - `pumatheme/guikit.py` generates ShapeShifter guiKits.
  - `recon/` holds Tiger-vs-Puma comparison crops and patched binaries.
- Puma 10.1 and Jaguar 10.2 `Extras.rsrc` live at:
  `/System/Library/Frameworks/Carbon.framework/Versions/A/Frameworks/HIToolbox.framework/Versions/A/Resources/Extras.rsrc`
  - Puma: 3,814,726 bytes, 12 resource types / 778 resources
    (`pxm#`: 642, `layo`: 95, ...).
  - Jaguar: 4,099,171 bytes, 12 resource types / 832 resources
    (`pxm#`: 693, `layo`: 97, ...).
- All 642 Puma `pxm#` IDs exist in Jaguar; Jaguar adds 51 IDs for newer
  widgets/states (ComboBox, XCheckBox, toolbar buttons, round text fields,
  drawers, Metal window assets, ...).
- Jaguar adds `layo` IDs 560 `ComboBoxLarge` and 565 `ComboBoxSmall`.
- Shared `pxm#` IDs whose geometry/state count differ (must be remapped, not
  blindly replaced): e.g. `350 LittleArrows`, `355 PopupButtonArrowSmall`,
  `356 PopupButtonArrowLarge`, `390 AsyncArrows`, `450/456/458 GrowBox*`,
  `2377/2465/2466 Round Button`, `2414 Large Round Button`,
  `2503 Sm Popup Button Arrows`.
- Resources that differ structurally and are still to analyze: `plut`,
  `clr#`, `clut`, `tmet`, `tinf`, `tdat`.
  - Puma has 6 `plut`; same IDs in Jaguar with updated lookups.
  - `clr#`: 47 colors in Puma, 48 in Jaguar.
  - `clut`: Jaguar adds id 2004 and enlarges 2000/2001/2002.
  - `tinf`: flags and trailing bytes differ (`...100000003f3f3f3f` Puma vs
    `...0069716c3f3f3f3f` Jaguar).
  - `tmet`: Jaguar has extra words.
- Puma `HIToolbox.rsrc` (3,294,177 bytes) holds many icons/cursors that on
  Jaguar live in `HIToolbox.rsrc` only 153,584 bytes with fewer types
  (icons relocated), so Puma's file cannot simply replace Jaguar's.

## Initial visual comparison (baseline captures)

- Baseline framebuffer captures of both VMs (`puma-baseline.png`,
  `jaguar-baseline.png` at 1920x1200) and menu-bar/title crops.
- Menu-bar rows at x=700 are identical for y=0..20 in both VMs; the
  bottom-edge blend into the desktop differs:
  - Puma: `(26,54,97)` / `(30,62,110)`
  - Jaguar: `(31,62,99)` / `(36,71,112)`
  - Window/titlebar and Aqua controls still need systematic comparison.
- Prior Tiger recon confirmed known differences to reproduce: Aqua button
  and menu-bar text shadows, darker Aqua tone, push-button/radio reflections
  removed in Jaguar, menu-bar label drop shadows removed in Jaguar, Dock
  pinstripes removed in Jaguar.

## Open technical questions

1. Exactly where Jaguar computes the darker Aqua tone and text shadows:
   - `HIServices` (Tiger work patched a font-style table there)
   - `HIToolbox` theme loading/drawing
   - `CoreGraphics` / WindowServer compositing
   - `AppKit` theme rendering
2. Whether replacing `Extras.rsrc` alone on Jaguar (with remapped pxm#
   states) reproduces most differences, and what remains for binary hooks.
3. Whether a system-wide permanent theme patch or a DYLD/runtime injector is
   acceptable once the mechanism is known.

## Next steps

- Create a controlled native test app to capture identical UI states on
  Puma and Jaguar (buttons, fields, tabs, progress bars, menus, windows).
- Parse and compare `tmet`, `tinf`, `clr#`, `clut`, `plut`, `tdat`, `layo`
  programmatically instead of raw hex dumps.
- Disassemble/inspect theme loading and drawing in Jaguar `HIToolbox`,
  `HIServices`, `CoreGraphics`, `AppKit`, WindowServer.
- Back up Jaguar system files and run safe resource experiments on a
  disposable copy/overlay first.

## Controlled TestUI harness and pxm artwork merge

- Wrote `scripts/testui.c` (Carbon) to display a deterministic window with
  push buttons (OK, pulsing Default, Cancel, Disabled), checkboxes, radios,
  popup, editable/password/static text, determinate and indeterminate
  progress bars, slider, horizontal/vertical scrollbars, tabs, group box,
  disclosure triangle and separator, plus an inactive second window.
- Built a framebuffer capture helper (`puma-capture`), mouse move/click
  helpers (`puma-mouse`, `puma-move`) and kept compiled binaries in
  `/Users/nicolas/puma-tools/` on the VMs (guest `/tmp` is wiped on reboot).
- Merged Puma `pxm#` pixel data into Jaguar's `Extras.rsrc` with
  `tools/build_extras.py`:
  - 630 shared IDs copied directly (identical canvas geometry and state
    count), 8 transplanted into same-geometry slots with extra states,
    4 geometry/state mismatches left as Jaguar, 51 Jaguar-only IDs kept.
  - Installed atomically (temp file in same directory + `mv`); MD5
    `e1f880c0fcd885c71327bfc34fc6cd89`.
  - Puma `pxm#` artwork accounts for most Aqua tone/reflection differences
    (buttons, radios, checkboxes, etc.).
- Lesson: replace mapped system files **atomically** (`cp` to a new file in
  the same directory then `mv`). In-place `cp` over a mapped executable
  produced stale/zero runtime pages and inconsistent results.
- Backups kept on Jaguar in `/var/backups/`:
  `Extras.rsrc.jaguar-orig`, `HIServices.jaguar-orig`,
  `LucidaGrande.dfont.jaguar-orig`, `CoreGraphics.jaguar-orig`,
  `HIToolbox.jaguar-orig`.

## Puma text shadows (HIServices)

- Found Jaguar's `HIServices` text-shadow style table at file offset
  `0x46114`, records of 16 bytes `>4hII` (outsets, style pointer, mask).
  Records 1..4 were zeroed in Jaguar; Puma has:
  - rec1 `(1,2,4,2)` ptr `0x9303f2f4` mask `0x5`
  - rec2 `(1,2,4,2)` ptr `0x9303f33c` mask `0x5`
  - rec3 `(1,2,3,2)` ptr `0x9303f2f4` mask `0x7`
  - rec4 `(1,2,4,2)` ptr `0x9303f380` mask `0x5`
- `tools/patch_text_shadows.py` fills those records using Jaguar's native
  style descriptor strings. Patched binary MD5
  `298661ae0dca5ce5a9afcf1d09566816`.
- Verified via runtime probe that `CoreAppearanceGetFontCGStyle` and
  `CoreAppearanceGetFontShadowOutsets` return Puma styles/outsets. Menu bar,
  window title and push-button text shadows now render.

## Puma font and unquantized glyph rendering

- Installed Puma's `LucidaGrande.dfont` (559,389 bytes, MD5
  `366abb052da001070e6c190d88c1aa77`) over Jaguar's (2,795,041 bytes),
  renamed font caches to `.jagorig` and rebooted.
- Text still differed subtly. Direct CoreGraphics probes showed Jaguar's
  `CGFontShouldQuantize` (`0x9372c2f0`) returns true, selecting libCGATS's
  quantized glyph bitmap path with a coarser subpixel phase grid.
- `tools/patch_coregraphics_text.py` changes its return to false (`li r3,0`
  at file offset `0x3c2f3`, `li r3,1; blr` -> `li r3,0; blr`), keeping the
  plain 8-bit path. Patched CoreGraphics MD5
  `d1c018291f938dc5c6ac6eaca1a62f33`, installed atomically and rebooted.
- Verified single-glyph renders at fractional x and size 14 match Puma with
  diff sum 0, and menu/title/button direct CG renders match Puma.

## Slider and scrollbar geometry (HIToolbox)

- Puma `tinf` offsets `0x24`/`0x26` are horizontal/vertical slider thumb
  width parameters (19/20 px). Jaguar `GetTrackLayoutID` hardcodes a 21.0 px
  minimum thumb width for plain sliders (`lis r0,0x41a8`), making slider
  travel 2 px shorter.
- Jaguar `GetThumbWidth` calls `_ceilf`, giving proportional scrollbar
  thumbs one extra pixel of width (e.g. 62 vs Puma 61).
- `tools/patch_hitoolbox_layout.py`:
  - `GetTrackLayoutID` at `0x92bde484`: `addi r9,r9,-1` -> `li r9,0` so
    plain sliders use the orientation/theme path.
  - `GetThumbWidth` at `0x92be1b94`: BL to `ceilf` redirected to a 40-byte
    trampoline at `0x92ba0f24` computing `-ceilf(-f31)` (floor).
  - Trampoline saves LR at `8(r1)` before `stwu r1,-32(r1)`; an earlier
    version saved LR in `r0` across the `ceilf` call and hung because the
    called function clobbered `r0`.
  - Resulting MD5 `f2e445a982d505e3232dd401bfb5c7fe`, installed atomically.
- Verified with `trackgeo` probes and the real TestUI window after reboot:
  slider and horizontal scrollbar regions are now **0 diff pixels** vs Puma
  (previously 374 and 183).

## Current TestUI comparison (Puma vs Jaguar, after all patches)

Regions with **0 different pixels** (active window unless noted):
inactive window, push OK/Cancel/Disabled, checkboxes, radios, popup,
editable text, password field, static text, tabs, group box, disclosure
triangle, separator, slider and horizontal scrollbar.

Remaining differences:

- **Animated controls**: default push button (pulsing, ~2,131 px) and
  determinate (~1,190 px) / indeterminate (~2,814 px) progress bars change
  every frame; single-frame diffs are phase differences, not yet proven
  identical.
- **Vertical scrollbar thumb** (508 px, max channel diff 13, mean ~0):
  same geometry, but fill tiling phase differs by 2 rows and cap frames
  differ (Puma uses top cap frame 14 / bottom 5; Jaguar uses 13 / 6). The
  Puma pxm# artwork bytes are identical after the merge; rendering order or
  fill origin in HIToolbox's LayoutEngine differs. Naively copying Puma v1
  `layo` 420 into Jaguar's v2 Extras crashes (`Bus error`, rc 138); restored
  Extras immediately. `work/Extras-test-layo420.rsrc` is a failed artifact,
  not for deployment.
- **Window title text** is shifted 1 px right on Jaguar (same glyph
  width/height).
- **Menu bar text** differs by about a 0.5 px horizontal phase; glyph
  rasterization matches, so this is HIToolbox menu-text placement.
- **Titlebar / menu-bar background** has small ±1–2 tone differences over
  wide areas (max larger at corners/text). `clut`/`clr#`/`plut`/`tmet`/
  `tinf` structural differences remain unmerged:
  - `clut`: Puma 2000/2001/2002 have 215/209/3 entries vs Jaguar
    251/212/218; Jaguar adds 2004.
  - `clr#`: 47 Puma vs 48 Jaguar entries.
  - `plut`: 6 IDs, small differences in 2/3/386/387.
  - `tmet`: Puma 300 bytes vs Jaguar 400 bytes; `tinf` flags/trailing bytes
    differ and `tdat` reference map updated.
- **Dock / desktop / menu-bar bottom edge** differences still to
  investigate (Puma Dock references `left.pdf`/`middle.pdf`/`right.pdf`,
  Jaguar uses `Aqua Blue` assets; menu-bar bottom-edge colors differ).
- Note: `CreateNewWindow` content rect `(120,70)-(1020,650)`; the window's
  titlebar frame is above it (screen y≈50..70 active, y≈670..690 inactive).

## Vertical scrollbar thumb solved (HIToolbox track drawing patch)

The remaining vertical scrollbar thumb difference was isolated with a
standalone `DrawThemeTrack` probe that reproduced the same thumb bytes as
TestUI.  Comparing Puma and Jaguar layout/drawing code showed:

- Puma 10.1 `LayoutEngine` works in CoreGraphics bottom-up coordinates
  (`FigureBoundaryPosCG` maps default top/bottom accordingly).
- Jaguar 10.2 switched LayoutEngine to top-left coordinates and only flips
  part rectangles locally in `DrawPartCG`.
- `CalculateSubIDCG` still uses bottom-up expressions:
  - flags `& 8`: Puma frame index is `(part.top - bounds.top) mod 16`
    (Jaguar used `(bounds.bottom - part.bottom) mod 16`).  This explains the
    off-by-one cap frames: Puma 14/5 vs Jaguar 13/6.
  - flags `& 4`: Puma phase is `bounds.top - part.top` (Jaguar used
    `part.bottom - bounds.bottom`).
- `DrawPartCG` anchor-2 placement for active patterned fills (state-data
  flags bit 2, e.g. the 16 px high thumb fill tile in a 26 px part rect)
  needs Puma's `y = rect.y + (rect.h - imageH)` offset.  Inactive/static
  anchor-2 users (state-data flags without bit 2) keep `y = rect.y`.

Implemented as `tools/patch_hitoolbox_track.py` on top of the layout patch:
- `0x92bb97d4`/`0x92bb9844`/`0x92bb9848`: substitute `part.y - bounds.y`
  for the flags-8 negative-state frame expression.
- `0x92bb9920`/`0x92bb9928`/`0x92bb992c`: drop the two height additions and
  swap `fsubs` operands to substitute `bounds.y - part.y`.
- `0x92ba58d8`: anchor-2 branch redirected to a 176-byte cave at
  `0x92ba0f80` that calls `GetPixMapListWidth`/`GetPixMapListHeight`,
  keeps `dest.x = rect.x + rect.w - imageW`, and computes
  `dest.y = rect.y + max(0, rect.h - imageH)` only when state-data flags
  have bit 2 set.
- Layout-patched input MD5 `f2e445a982d505e3232dd401bfb5c7fe` -> final MD5
  `a83cafd5a0893d22474527d0427452fa`, installed atomically on Jaguar.

Verification:
- Standalone active and inactive vertical track probes: **0 diff pixels**
  vs Puma.
- Fresh TestUI on Jaguar (`testui-jag-v7.ppm`) vs Puma (`testui-puma.ppm`):
  - Inactive window: **0 diff**.
  - Vertical scrollbar, vertical thumb, horizontal scrollbar, horizontal
    thumb: **0 diff**.
  - Push OK/Default-adjacent border, Cancel, Disabled, checkboxes, radios,
    popup, edit/password/static text, slider, tabs, group box, disclosure,
    separator: **0 diff**.
  - Remaining active-area differences are only animated controls (pulsing
    default button and determinate/indeterminate progress bars) plus the
    already-known menu/title/tone items.

## Reproducible deploy and revert scripts

Added host-side scripts:

- `scripts/deploy.py`:
  - Fetches pristine Jaguar originals from `/var/backups/*.jaguar-orig`
    (or verifies current files match known pristine MD5s on first deploy).
  - Rebuilds all artifacts from those originals with the repository tools:
    `Extras.rsrc` merge, `HIServices` shadow patch, `CoreGraphics`
    `CGFontShouldQuantize` patch, `HIToolbox` layout + track patches, and
    Puma `LucidaGrande.dfont`.
  - Verifies every artifact MD5 before uploading.
  - Uploads staged files in one tar stream, verifies MD5s on the guest,
    validates/creates backups, and atomically installs each file
    (same-directory temp + `mv`, root:wheel, mode 755 binaries/644 data).
  - Renames font caches (`.coveredCharCache`, `.default.fcache`) to
    `.jagorig` if present, reboots by default, waits for SSH, and verifies
    installed MD5s.  `--no-reboot` is supported.
- `scripts/revert.py`:
  - Verifies all `/var/backups/*.jaguar-orig` MD5s first.
  - Atomically restores the five pristine Jaguar files, restores original
    font cache names from `.jagorig`, reboots by default, and verifies
    original MD5s.
- `scripts/deploylib.py`: shared target table, SSH/sudo helpers, config
  loader.  Local connection info/config is untracked (`scripts/vm.local`,
  ignored by `*.local`).

End-to-end verification performed on Jaguar:
- `deploy.py` from pristine state -> final MD5s verified after reboot.
- `revert.py` -> pristine MD5s verified after reboot.
- `deploy.py` again -> final MD5s verified after reboot.
- `deploy.py --no-reboot` also tested.

## Menu-bar clock shadow restored with Puma's Clock.menu

Puma's menu-bar date has a soft shadow; Jaguar's did not.  Investigation:

- Puma's `/System/Library/CoreServices/Menu Extras/Clock.menu` contains its
  own `Clock` executable (MD5 `2ac428a24cce2692e297711210456467`) with
  `MBCView`/`AppleClockExtra` classes and the shadow style string
  `{ Style = Shadow; Height = 2; Radius = 2; Azimuth = 90; Ka = 0.6; }`.
  `MBCView -drawRect:` wraps the digital text drawing in
  `CGSReadObjectFromCString(style)` + `CGSUniqueCString("Style")` +
  `CGSSetGStateAttribute(graphicsPort, key, style)`, then draws via
  `NSAttributedString`/`NSCell`.  Its display format is generated from
  `NSTimeFormatString` plus `com.apple.MenuBarClock` preferences (`ShowDay`,
  `AppendAMPM`, `DisplaySeconds`), yielding `%a %1I:%M%p` here.
- Jaguar's `Clock.menu` has no executable.  SystemUIServer itself carries
  its own `MBCView`/`AppleClockExtra` classes, and its
  `_canLoadClass:` only accepts a hardcoded whitelist of menu-extra class
  names.  Its `MBCView` uses localized `MBC_CLOCK_FORMAT_STRING` resources
  from the bundle and has no text-shadow setup.
- A naive swap with Puma's bundle either used Jaguar's already-loaded
  classes or (with a renamed class not on the whitelist) was silently
  skipped.  Loading Puma's bundle with Info.plist `NSPrincipalClass =
  AppleClockExtra` against Puma's resources lacking the Jaguar localization
  keys produced the diagnostic text `Sun Sunday 9:47 AM`, confirming
  Jaguar's built-in `MBCView` was active.

Fix (`tools/patch_clock_bundle.py`):

- Rename Puma's conflicting classes in its executable to unique names that
  keep the same or smaller string size: `MBCView` -> `PBCView`;
  `AppleClockExtra` -> `WorkspaceMenu`.
- `WorkspaceMenu` is one of Jaguar SystemUIServer's whitelisted but unused
  menu-extra principal class names, so SystemUIServer loads the Puma bundle
  through its normal `NSBundle -principalClass` path.
- Set Puma's `Info.plist` `NSPrincipalClass` to `WorkspaceMenu`.  All actual
  rendering, resources and shadow code remain Puma's.
- Jaguar CoreGraphics' `_CGStyleCreateWithDictionary` accepts Puma's shadow
  keys (`Style=Shadow`, `Ka`, `Height`, `Radius`, `Elevation`, `Azimuth`,
  `Saturate`) and the shadow renders correctly through the Puma view.
- Patched binary MD5 `6e892ed59ec7b24f9a38afa87392d60f`, patched Info.plist
  MD5 `9ee8e535dd64aab26967072bc018eaa6`.  Original Jaguar Clock.menu is
  backed up as `/var/backups/Clock.menu.jaguar-orig.tar`.
- Verified desktop capture after reboot shows `Sun 10:14 AM` with the same
  shadow/font appearance as Puma; diagnostic `%a ` -> `ZZ ` patch confirmed
  Puma's `MBCView` was the active implementation.

## System Preferences pane icons matched to Puma 10.1

Compared every `/System/Library/PreferencePanes/*/Contents/Resources/*.tiff`
between Puma and Jaguar:

- Most icons are already byte-identical (including `PrefApp.icns`,
  `Next.tiff`, `Previous.tiff`, Displays `Displays.tiff` == Puma
  `Monitors.tiff`, Login Items == Puma `Login.tiff`, My Account == Puma
  `UsersPref.tiff`, Sound/Network/Sharing/etc.).
- Four icons changed between 10.1 and 10.2 and are now replaced with Puma's
  original TIFFs:
  - `DesktopPictures.prefPane/Contents/Resources/DesktopPictures.tiff`
  - `Keyboard.prefPane/Contents/Resources/Keyboard.tiff`
  - `Mouse.prefPane/Contents/Resources/Mouse.tiff`
  - `UniversalAccessPref.prefPane/Contents/Resources/UniversalAccessPref.tiff`
- System Preferences also caches pane icons in
  `~/Library/Caches/com.apple.preferencepanes.cache`.  The deploy script now
  renames/removes that cache (`*.jagorig` backup) so it is rebuilt with Puma
  icons; revert restores the original cache.

Verified System Preferences after reboot with a fresh cache: Desktop,
Keyboard, Mouse and Universal Access display the Puma 10.1 artwork.

## Deploy/revert updates for Clock.menu and pane icons

- `scripts/deploylib.py`: added the four icon file targets with pristine
  Jaguar/final Puma MD5 checks, and `CLOCK_BUNDLE` with full original/final
  file manifests and tar backup.
- `scripts/deploy.py`: builds the four icons from `PUMA_PREF_PANES`, runs
  `tools/patch_clock_bundle.py` on `PUMA_CLOCK_BUNDLE`, uploads all targets
  plus the staged `ClockMenu` directory, verifies every MD5, creates missing
  backups, atomically installs files and swaps the Clock bundle directory,
  and invalidates the preference-pane cache.
- `scripts/revert.py`: verifies file backups and Clock tar backup content
  against original MD5s, atomically restores all files and the original
  Clock bundle directory, restores font/preference caches, reboots, and
  verifies original MD5s.
- End-to-end tests: `deploy.py --no-reboot` + final verification, then
  `revert.py --no-reboot` + original verification, then full `deploy.py`
  with reboot + final verification.  All succeeded.
- Backups now present on Jaguar under `/var/backups/`:
  `DesktopPictures.tiff.jaguar-orig`, `Keyboard.tiff.jaguar-orig`,
  `Mouse.tiff.jaguar-orig`, `UniversalAccessPref.tiff.jaguar-orig`, and
  `Clock.menu.jaguar-orig.tar` alongside the original five system backups.
- Added a brief retry in `deploylib.Remote.run` for the Jaguar VM's
  occasional auth-only `Permission denied` SSH failure between rapid
  connections; commands are never retried on other errors.

## Dock background matched with Puma's patterns via a Jaguar code cave

Jaguar's Dock replaced Puma's translucent pinstriped background with a flat
white fill (alpha ~0.4) plus two simple 1 px border overlays (white 0.5 and
black 0.15).  Puma's Dock draws:

- a base fill using Puma's 8×8 `middle.pdf` pattern at alpha 0.55;
- narrow left/right pattern strips from `left.pdf`/`right.pdf` that shade
  the first/last few pixels;
- a grey edge overlay: RGB `0.91764` (`0x3f6aea74`), alpha `0.55`;
- a white highlight overlay: RGB `0.975` (`0x3f79999a`), alpha `0.8`.

All Puma pattern/overlay layers use Copy compositing and let WindowServer
composite the Dock window, which is what creates the frosted pinstripe look.

Attempting to run Puma's Dock.app directly on Jaguar was a dead end: it links
against a private `HIServices.framework` missing from 10.2, and copying in
Puma's framework made Dock crash with obsolete CGContext/CGS errors.  Jaguar's
Dock was restored and the private framework removed.

Instead, `tools/patch_dock.py` patches a pristine Jaguar `Dock.app` binary and
resources:

- Puma's three PDFs are actually embedded 8×8 RGB images.  They are rasterized
  with macOS `sips` (verifying Puma MD5s `9163a5d...` left, `bdfd985...`
  middle, `2f1a808...` right), converted to 8×8 RGBA PNGs with alpha 140
  (`round(0.55 × 255)`), and written as `Contents/Resources/left.png`,
  `middle.png`, `right.png`.
- Pattern phases were aligned to the Jaguar Dock window: middle is shifted by
  one row; left/right strips use Puma's edge pattern rows with +3 row phase
  and map the shaded edge columns to the strip pixel columns (left cols 3/4
  from left.pdf cols 0/1; right cols 5/6 from right.pdf cols 6/7).
- A new `__PUMA` Mach-O segment is appended at VM address `0x40000`, file
  offset `0x37000`, one page, max/init protection 7.  A new `LC_SEGMENT` load
  command is placed in spare header padding (original ncmds 64, sizeofcmds
  8408).  The page holds compiled Puma-style painter code and absolute resource
  paths.
- `tools/dock_cave.c` is compiled on Puma's GCC 2.95.2 with
  `cc -O2 -fno-pic -c`; it has no external relocations and calls only fixed
  Jaguar Dock entry points (`0x24510` `MakeImagePattern`, `0x2b368`
  `CFURLCreateFromFileSystemRepresentation`, `0x2b624`
  `CGDataProviderCreateWithURL`, `0x2b610`
  `CGImageCreateWithPNGDataProvider`, `0x2cee8` `CGContextSetFillPattern`,
  `0x2af08` `CGContextFillRect`, `0x2aef4` `CGContextFillRects`, etc.).
  It caches the three CGPatterns at `0x40f00` and implements `fill_middle`,
  `fill_overlay2`, and the Puma-geometry grey overlay (`draw_overlay1_geom`).
  Compiled `.text` is 1416 bytes, SHA-256
  `6930fb8a34fa36010aee97c73d9a4d4c9830490c9d5068d1debdbfe5543e6d96`,
  embedded in `patch_dock.py` with verification.
- Three Jaguar Dock call sites are redirected (original instruction words are
  checked first):
  - `0x6548` (`CGContextFillRect`, original `0x480249c1`) -> `fill_middle`;
  - `0x68d0` (`CGContextFillRects` inner overlay, original `0x48024625`) ->
    `nop` (`0x60000000`), since `fill_middle` now draws the grey overlay;
  - `0x6b64` (`CGContextFillRects` outer highlight, original `0x48024391`) ->
    `fill_overlay2`.
- Compiler pitfall: float arithmetic emitted unresolved `saveFP`/`restFP`
  calls.  Splitting float add/sub into noinline volatile-FPR helpers
  (`fadd_bits`/`fsub_bits`) removed all undefined symbols; the object symtab
  and `.text` are checked before embedding.
- Final patched Dock binary MD5 `324c8723fa74a19b9671ec537ba83441`; PNG MD5s
  left `7557821773042fb4025b68d3a195fef4`, middle
  `62468db88b1b46702a7fd7b2e8a6167c`, right
  `0360b94462cbb660e47b0b30c4011895`.

Result after reboot: Jaguar's Dock stays running with Puma's pinstripes,
edge shading and bright border, while retaining Jaguar's Dock functionality
and Quartz Extreme.  Residual differences are about 1 px of Dock window
geometry (Jaguar border at screen row 1125 vs Puma 1126, slightly different
width/position) and further small pattern detail; left as polish.

## Deploy/revert updates for Dock.app and theming guide

- `scripts/deploylib.py`: added `DOCK_BUNDLE` with full original/final file
  manifests (17 original files + 3 generated PNGs), pristine Dock fetch from
  the guest tar backup (or live bundle on first run), staging/verification
  for the Dock.app directory, and orig/final verification including absence
  of the generated PNGs after revert.
- `scripts/deploy.py`: validates `PUMA_DOCK_RESOURCES`, runs
  `tools/patch_dock.py`, verifies the built Dock.app files, verifies/creates
  `/var/backups/Dock.app.jaguar-orig.tar` (checking the pristine Dock MD5),
  and atomically swaps the staged Dock.app directory into place.
- `scripts/revert.py`: verifies the Dock tar backup contents against all
  original MD5s, restores the pristine Dock.app via directory swap, and
  verifies original files/MD5s after reboot.
- End-to-end tests on Jaguar: `revert.py --no-reboot` -> original verified;
  `deploy.py --no-reboot` -> final verified; full `deploy.py` with reboot ->
  final verified and Dock running with Puma pinstripes; full `revert.py` with
  reboot -> pristine original verified; full `deploy.py` with reboot -> final
  state restored and verified.  `PUMA_DOCK_RESOURCES` added to untracked
  `scripts/vm.local`.
- Added `docs/THEMING-GUIDE.md`, a readable explanation of the whole approach
  (resource transplants, text/font fixes, HIToolbox layout/track patches,
  Clock class compatibility shim, preference icons, Dock Mach-O code cave,
  atomic deploy/revert and remaining polish), linked from `README.md`.

## Persistent local config and preflight validation

- Local SSH helper moved from `/tmp` into ignored `scripts/jaguar-ssh.local`
  and Puma asset copies into ignored `work/puma/` (Extras.rsrc,
  LucidaGrande.dfont, Clock.menu, PreferencePanes, DockResources), so host
  `/tmp` cleanup or reboot does not break `deploy.py`/`revert.py`.
- `scripts/vm.local` now points at those persistent ignored paths; none of
  these local files are tracked or committed.
- `scripts/deploylib.py` validates required connection settings
  (`JAGUAR_SSH`/`JAGUAR_TARGET`, `JAGUAR_SUDO_PASS`) and deploy asset paths
  before any remote command or patch tool runs, and supplies
  `SSHPASS` from `JAGUAR_SUDO_PASS` for `sshpass -e` helpers.
- Verified missing-config and missing-asset runs fail immediately with clear
  messages; then ran `deploy.py --no-reboot` without `SSHPASS` in the
  environment using the persistent paths, successfully building and
  installing all artifacts.

## Optional CoreGraphics font-rendering patch toggle

- Added `deploy.py --no-font-rendering-patch` (and `--font-rendering-patch`
  override, plus `FONT_RENDERING_PATCH=0/1` config/env setting) to skip only
  `tools/patch_coregraphics_text.py` when Jaguar's native glyph rendering is
  preferred.
- When disabled, the staged CoreGraphics file is the pristine Jaguar binary
  (`3f1cdac45fe22f5bbf323938aa1b81e4`) and all deploy/upload/install/post-reboot
  MD5 checks use that expected MD5.  Puma's LucidaGrande font and the
  HIServices text-shadow patch (`298661ae0dca5ce5a9afcf1d09566816`) remain
  applied.
- Tested default deploy (`CoreGraphics` patched MD5
  `d1c018291f938dc5c6ac6eaca1a62f33`), no-font deploy with `--no-reboot`
  (installed pristine CoreGraphics MD5 confirmed), and full no-font deploy
  with reboot (`Verified installed MD5s`, shadow/font patches still present).
- Documented the flag in README and added a small AI-assistance credit.

## Tiger 10.4 target added; simple CLI and Puma asset fetcher

Added Mac OS X 10.4.11 (8S165) Tiger VM as a second supported target and
simplified the host-side workflow to positional arguments (no environment
variables required):

- `scripts/fetch_puma.py <puma-ip> <ssh-password>` fetches Puma's
  Extras.rsrc, LucidaGrande.dfont, Clock.menu, Dock PDF patterns and the four
  preference-pane TIFFs over password SSH (sshpass -e with legacy SSH
  options), verifies their MD5s, and stores them in ignored `work/puma/`.
- `scripts/deploy.py <jaguar|tiger> <ip> <ssh-password>` builds, uploads,
  installs atomically, reboots and verifies target artifacts.  `--no-reboot`
  and `--no-font-rendering-patch` (Jaguar) are supported; `-` prompts for the
  password, and `--user`/`--port` default to `nicolas`/22.
- `scripts/revert.py <jaguar|tiger> <ip> <ssh-password>` restores the target's
  pristine backups and verifies original MD5s.
- `scripts/deploylib.py` now has generic `TARGET_*` connection settings,
  per-target profiles, Puma asset paths defaulting under `work/puma/`,
  generic file/bundle install/upload/verify helpers, and direct SSH via
  sshpass.  Legacy `JAGUAR_*` config keys are only read as fallbacks.

Tiger originals fetched for analysis/build:
- Extras.rsrc MD5 `4add805b0aafccfb0585b3c0019175ae`
- HIServices MD5 `66e2293769351eef2f51bc4fd517bbaf`
- LucidaGrande.dfont MD5 `ee6435fafa0704c641292ead5007b619`
- HIToolbox MD5 `196fcf4cc4d1b523695ac03835267748`
- CoreGraphics MD5 `969da2ca8eaabaddc3f0542e4bd07296`
- Dock binary MD5 `efc65a85f226b722df9b6c6eb43b7991`

Tiger Puma artwork merge (`tools/build_extras_tiger.py`):
- Based on the earlier Tiger 10.4 Puma Chrome investigation: titlebars
  2004/2005/2267/2210/2216/2217 transplanted, 9 live large window buttons
  (4690/4700/4710 and Graphite 13176-13181) remapped from Puma legacy
  buttons with 19x19 -> 17x17 crop and state maps, 18 small/smallest window
  buttons remapped, and 504 matching control resources merged (Aqua push
  buttons 4 -> 5 states).
- 545 pxm# resources changed total; final Tiger Extras.rsrc MD5
  `b4da14399474b7e4c5a1fb8d2ec63818`.

Tiger text shadows (`tools/patch_text_shadows_tiger.py`):
- Same style table offsets as earlier Tiger work but current binary MD5
  differs; records 1/3/4 filled from record 7 template with Puma outsets
  (1,2,4,2)/(1,2,3,2), mask 7, style types 2/1; type-2 RGBA set to black/0.85
  and type-1 alpha code patched to 0x3c003f19.
- Final Tiger HIServices MD5 `19a7694df468b9e05e5b51e6e2c018fd`.

Tiger Puma font fix (`tools/build_puma_font_tiger.py`):
- Copying Puma's LucidaGrande.dfont directly made Tiger ATS report
  `ATSFontGetGlyphCount returned 0; FOCountGlyphs returned 258`, and the UI
  fell back to Helvetica.
- Puma's dfont sfnt resources lack `OS/2` and `gasp` tables that Tiger's font
  engine requires; Tiger's font has them.  The tool extracts Puma's regular
  and bold sfnt resources, injects Tiger's `OS/2`/`gasp` tables, recalculates
  sfnt checksums/head checksum adjustment, and writes a new dfont preserving
  Puma's glyph outlines, hinting, metrics, FOND and AAT tables.
- Final Tiger LucidaGrande.dfont MD5 `3e08d1a34a58508f1e13d2a1986a7578`;
  after reboot `ATSFontGetGlyphCount` returns 1286 and no new glyph-count
  mismatch messages appear in system.log.

Tiger deployment verification:
- `deploy.py tiger <ip> a --port <port> --no-reboot` -> DEPLOY_OK.
- Full `deploy.py tiger ...` with reboot -> final MD5s verified.
- `revert.py tiger ... --no-reboot` restored originals, then deploy restored
  final state.
- New scripts also verified on Jaguar: `deploy.py jaguar ... --no-reboot`,
  `revert.py jaguar ... --no-reboot`, and deploy again all succeeded.
- Note: the local Tiger VM is behind user-mode NAT for this session, so a
  temporary local tunnel was used for testing; default scripts assume normal
  SSH-reachable local-network hosts as requested.

Remaining Tiger work:
- Menu bar must be pixel-identical to Puma, except the Spotlight slot should
  show Puma pinstripes underneath rather than Tiger's glossy Aqua bar.
- Port HIToolbox slider/scrollbar geometry and track frame/phase patches.
- Port Clock.menu shadow compatibility, Dock background, preference icons,
  and evaluate the CoreGraphics font-rendering patch on Tiger.

## User feedback / pending Jaguar polish (not yet fixed)

- Finder still looks like Jaguar rather than Puma:
  - Puma Finder's toolbar arrow PICTs are in `Finder.app/Contents/Resources/
    English.lproj/Localized.rsrc` IDs 7600-7609; Jaguar's corresponding PICTs
    differ, and Jaguar added Forward arrow PICTs 7610-7618.
  - Puma's `toolbar.plist` has only `BACK, SWCH, sepa, COMP, HOME, FAVS, APPS`
    (no default `FRWD` or `SRCH` items); Jaguar adds Forward and Search.
  - Puma's Finder Resources include old-style `.icns` icons (`computer.icns`
    black monitor, `home.icns`, `favorites.icns`, etc.); Jaguar stores shared
    icons in `SystemIcons.bundle/Contents/Resources/SystemIcons.rsrc`
    (`icns` IDs -21675 etc.) and its toolbar Computer icon is the newer blue
    monitor instead of Puma's black monitor.  Puma's `home.icns` matches
    SystemIcons -21684 exactly; other toolbar icons need comparison/remap.
  - Puma `Finder.rsrc` itself differs mainly by Jaguar-added column-view PNG
    resources/strings; PICT 7700-7703 are byte-identical.
- Mail initial setup dialog buttons currently lack the Puma push-button text
  shadow.  Needs checking whether those buttons use a different theme font id
  / HIServices style record than Jaguar's patched records 1..4.

## Tiger Spotlight menu-bar pinstripes

- Tiger's Spotlight status item (Search.bundle) uses 46x22 TIFFs
  `MDSearchWidget_Normal-1.tiff` (active) and `Normal-6.tiff` (inactive)
  containing a glossy white Aqua capsule around the Spotlight icon.
- Added `tools/build_search_widget_tiger.py`: verifies original TIFF MD5s
  (`81200a66...` / `007c102e...`), preserves the original Spotlight icon
  pixels, replaces the capsule with Puma's 22 menu-bar pinstripe rows and
  Puma's rounded top-right corner pixels, and writes replacement TIFFs
  (final MD5s `b6ae0c5124e88ad8bec6a5a21d1f652d` and
  `846ff219cd3d81b5bcd83ed6083d17f3`).
- Added both TIFFs as Tiger target files in `scripts/deploylib.py` and
  invoked the builder in `scripts/deploy.py`; deploy/revert backup and MD5
  verification handle them like other targets.
- Verified on Tiger after full deploy + reboot: Spotlight icon remains, sits
  directly on Puma pinstripes, and the glossy Aqua capsule is gone.

## Jaguar Finder toolbar and Computer icon matched to Puma

- Added Puma Finder assets to `scripts/fetch_puma.py` and
  `scripts/deploylib.py`:
  - `Finder Localized.rsrc` (`English.lproj/Localized.rsrc`) — Puma Back
    arrow PICTs `7600`, `7601`, `7602`, `7605`-`7609` transplanted into
    Jaguar's resource file; Jaguar's added Forward PICTs `7610`-`7618` are
    untouched but no longer referenced by the default toolbar.
  - `toolbar.plist` — Puma's default toolbar items only (`BACK`, `SWCH`,
    separator, `COMP`, `HOME`, `FAVS`, `APPS`), removing Jaguar's default
    Forward and Search items.
  - `SystemIcons.bundle/Contents/Resources/iMac.icns` — replaced with
    Puma Finder's black-monitor `computer.icns`.
- `tools/build_finder_jaguar.py` verifies all source MD5s and produces:
  - `Finder Localized.rsrc` MD5 `fa7e84955723e2083d5d44f9353ee477`
  - `toolbar.plist` MD5 `61daa0292eff808290c5a9b97ce94773`
  - `iMac.icns` MD5 `c577409f649da80d41b31dcd74d8fa69`
- Replacing `Finder.rsrc` was not needed; Puma's `home.icns` already matches
  Jaguar's SystemIcons entry and the remaining Finder.rsrc differences are
  Jaguar column-view/strings additions.
- Verified visually on Jaguar: Finder shows the Puma Back arrow, no default
  Forward/Search buttons, and the black-monitor Computer icon.

## Jaguar Cocoa push-button text shadows restored in AppKit

- Follow-up diagnosis: the missing shadows on AquaTerm preferences buttons
  and Mail's initial setup dialog were not caused by HIServices font records.
  Puma's AppKit has `-[NSButtonCell _setTextShadow]` and calls it from
  `-[NSButtonCell drawInteriorWithFrame:inView:]` at two title-drawing
  sites:
  1. normal direct title draw: `+[NSGraphicsContext saveGraphicsState]`,
     `[self _setTextShadow]`, `_drawCenteredVerticallyInRect:`,
     `+[NSGraphicsContext restoreGraphicsState]`;
  2. cached title draw into a locked `NSImage`, where the shadow is set while
     `lockFocus` is active.
  Both calls are conditional on `_hasImage == 0` (title-only cells).
- Puma's `_setTextShadow` parses `{ Style = Shadow; Height = 2; Radius = 2;
  Azimuth = 90; Ka = 0.6; }` with `CGSReadObjectFromCString`, gets
  `[[NSGraphicsContext currentContext] graphicsPort]`, interns `"Style"` with
  `CGSUniqueCString`, and calls `CGSSetGStateAttribute`.  Jaguar removed the
  helper and both calls from `NSButtonCell`, but still contains the identical
  descriptor string at `0x93443ab4` and the same inlined setup in
  `-[NSStatusBarButtonCell drawWithFrame:inView:]`.
- Added `tools/patch_appkit_jaguar.py` for pristine Jaguar AppKit
  (`e374e82118f50ab695ede1174ef1c5f3`):
  - inserts a position-independent PPC code cave in Mach-O header padding at
    `0x93070e70` (inside executable `__TEXT`, before `__text`);
  - redirects the two `objc_msgSend_stret` title-draw calls in
    `drawInteriorWithFrame:inView:` (`0x931014b8` direct, `0x931012f4`
    cached) through cave entries;
  - checks `_hasImage` via `objc_msgSend` and skips image cells, matching
    Puma; applies the Ka=0.6 shadow using AppKit's existing CoreGraphics
    functions;
  - computes all AppKit addresses PC-relative so dyld slides are safe, reads
    selectors through runtime-fixed `__message_refs` cells, and reuses the
    existing writable `__DATA` shadow cache cell used by
    `NSStatusBarButtonCell`;
  - keeps local variables at/above `0x50(r1)` (outside PPC ABI linkage and
    parameter save areas) and preserves caller arguments/callee-saved regs.
- Corrected two mistakes while developing the cave:
  - Passing raw selector-name string addresses directly to `objc_msgSend`
    fails on Jaguar because runtime `SEL`s are selector objects; selectors
    must be loaded from `__message_refs` cells (as normal AppKit code does).
    This first cave caused AppKit exceptions and prevented windows containing
    push buttons from opening properly.
  - Storing saved arguments at `0x20`-`0x3c(r1)` let callees overwrite them
    in the PPC parameter save area, corrupting the restored title-draw call.
    Moving locals to `0x50(r1)` and larger fixed the crash.
- Testing note: running AppKit through `DYLD_FRAMEWORK_PATH` is not a valid
  harness for this binary — even pristine AppKit fails because its
  `__message_refs` cells are not fixed up under that override.  Verified
  instead by installing the patched framework atomically and testing a Cocoa
  button-cell draw harness plus the real apps.
- Final Jaguar AppKit MD5 `57e878b4ad000168aff75b3e9391d285`.
- Verified after reboot on Jaguar:
  - AquaTerm preferences Apply/Close button titles now have the Puma gray
    shadow (compared pixel crops against pre-patch captures).
  - Mail's initial setup dialog Quit/OK buttons now render with the same text
    shadow pattern as Puma's Mail setup dialog (side-by-side crop comparison).
  - `scripts/deploy.py jaguar ...` full build/install/reboot -> `DEPLOY_OK`
    and all final MD5s verified, including the new AppKit and Finder targets.
  - `scripts/revert.py jaguar ...` full revert/reboot restored original MD5s
    (including AppKit `e374e821...`), then deploy restored the final theme.
- Both tracked Jaguar follow-ups in `TODO.md` are now complete.

## Tiger menu bar corner, lines, shadows and clock

- Root menu caps: Tiger's `pxm#2028` is 16x22 and HIToolbox uses the outer
  8 px from each side; Puma's is 12x22 with 6 px rounded corners.  Direct
  substitution left a glossy bright pixel at row 0 col 6/7.  Building a
  16x22 symmetric image from Puma's first 6 columns + 2 columns of Puma
  `pxm#2029` fill, and 2 fill columns + Puma's last 6 columns, makes the
  top-left and top-right corners pixel-identical to Puma (corner diff 0).
- Vertical lines between menu labels came from `_HIThemeDrawMenuTitleInternal`
  (0x932cb298) calling `__ThemeImageDraw` (0x932cb3d0, image ID 79/80) for
  each title over the already-painted full menu-bar pinstripes.  Replacing the
  call with `li r21,0; nop; nop` removes the lines without altering the
  pinstripes or selected-menu highlight.
- Text shadows: Tiger's HIServices style table returns no CGStyle for the
  menu-title font records, and forcing a CGStyle for the bold application
  name (font 101) made its text disappear entirely.  Instead,
  `tools/patch_hitoolbox_tiger.py` places a PIC PPC cave in HIToolbox Mach-O
  header padding at 0x93294200 and redirects
  `HIMenuBarView::DrawTextTitle`'s setup (0x932cb75c) into it.  The cave
  clears any theme CGStyle with `CGContextSetStyle(ctx, NULL)`, sets
  `CGContextSetShadow(ctx, CGSizeMake(0.5, -1.0), 1.5)` (Quartz default
  black/0.333; Tiger's menu-bar context is y-flipped so -1 is downward),
  calls `HIThemeDrawTextBox`, then clears the shadow with
  `CGContextSetShadowWithColor(ctx, {0,0}, 0, NULL)` before returning to the
  original epilogue (0x932cb774).  This gives every menu title, including
  the bold application name, Puma's soft drop shadow without affecting the
  background or subsequent titles.  CoreGraphics and libCGATS are left
  pristine; HIServices is restored to its original MD5.
- `CGSize` is passed in GPRs r4/r5 (float bit patterns) to
  `CGContextSetShadow`/`CGContextSetShadowWithColor` on PPC, with the blur
  in f1 and colour in r7; passing the offset in f1/f2 silently produced no
  shadow.  The cave preserves all caller nonvolatile registers (notably r25
  in `DrawSelf`), restores its own 0x60-byte frame, and calls the bound
  `CGContextSetStyle` PIC stub so runtime CoreGraphics slide is handled.
- Clock: Puma's `Clock.menu` binary and resources work on Tiger with the
  same `MBCView`/`AppleClockExtra` -> `PBCView`/`WorkspaceMenu` renames used
  for Jaguar (`tools/patch_clock_bundle.py`); Tiger's SystemUIServer
  whitelists `WorkspaceMenu`.  Added `CLOCK_BUNDLE_TIGER` to the Tiger
  profile, verified the Puma date/clock shadow on the menu bar.
- Final Tiger profile MD5s: HIToolbox `e886b595c80f714b5e602881c58c6747`
  (orig `196fcf4cc4d1b523695ac03835267748`), Extras.rsrc
  `e5c102a36da878c3fdd5bed927215aac`, HIServices
  `66e2293769351eef2f51bc4fd517bbaf` (unpatched), Clock binary
  `6e892ed59ec7b24f9a38afa87392d60f`.
- Verified full `deploy.py tiger ...` and `revert.py tiger ...` cycles with
  reboot and MD5 checks.  Remaining Tiger gap: small glyph rasterization is
  still slightly heavier than Puma 10.1 (Tiger CoreGraphics/ATS hinting);
  shadow, position, corner, lines and clock now match.

## Fresh Tiger VM (192.168.64.4) rebase and revert ATS fix

- The previous Tiger VM was replaced by a brand-new 10.4.11 (8S165) install.
  Before any changes, its files were backed up on the guest to
  `/var/backups/*.tiger-orig` (plus `CoreGraphics.tiger-orig`,
  `libCGATS.A.dylib.tiger-orig`, `libRIP.A.dylib.tiger-orig` and
  `Clock.menu.tiger-orig.tar`) and fetched locally to
  `work/tiger-original-fresh-64.4/` (ignored by git).
- Fresh-install binaries differ from the previous VM's pristine copies only
  in prebinding stub displacements (24 bytes in HIToolbox, 36 in
  HIServices, 21 in CoreGraphics, 12 in libCGATS; code identical, segment
  VAs unchanged), so all patch offsets/VAs remain valid.  The previously
  reconstructed libCGATS prologue was also validated: it is byte-identical
  to the fresh pristine file outside those prebinding bytes.
- Tiger MD5 constants rebased to this VM: HIToolbox orig
  `8706f99eae369d53192ca61368e5ba71`, patched
  `b6d2c303d37c723997c7a77c900ff802`; HIServices (unpatched)
  `9cda9be142e6d52718a81555adc5fe78`.  Extras.rsrc, LucidaGrande.dfont,
  SearchWidget TIFFs and Clock.menu originals are unchanged.
- Bug found by pixel comparison: `revert.py` restored `LucidaGrande.dfont`
  but did not clear the Tiger ATS caches (deploy does).  ATS kept the
  database built for the deployed Puma font, Lucida Grande stopped
  resolving (CG probe advance 0.0), and the whole system fell back to
  Helvetica (menu `File` moved x=119 -> 122, `Window` x=304 -> 311).
  Fixed by clearing `/Library/Caches/com.apple.ATS/*/{*.fcache,fonts.db,
  annex.db,annex_aux}` in `make_revert_script`, mirroring deploy.
- Verified: manual ATS clear + reboot restores Lucida Grande (advance
  150.1982 vs Helvetica 141.6035); full deploy -> fixed revert cycle then
  gives a menu bar pixel-identical (diff 0) to the manual-clear native
  state, with the original font MD5 `ee6435fa...` installed.

## Tiger menu shadow pixel fit

- The previous cave (`CGContextSetShadow`, offset (0.5,-1), blur 1.5,
  default alpha 0.333) left the shadow too weak on the right fringe and
  the wrong decay below the glyphs.  Puma's actual shadow (from its
  CGStyle dictionary Height=2/Radius=2/Azimuth=90/Ka=0.85, converted
  through Tiger's `_CGStyleCreateWithDictionary`/`CGStyleCreateShadow2`
  field mapping) does not map 1:1 onto `CGContextSetShadowWithColor`
  parameters in the WindowServer context, so the parameters were fitted
  empirically against Puma's menu-bar pixels (darkness below the
  baseline is the clean shadow-only zone; right-fringe pixels are
  contaminated by the separate glyph-raster difference).
- Fitted cave (explicit colour via slot+delta calls to
  `CGColorSpaceCreateDeviceRGB`/`CGColorCreate`/`CGContextSetShadowWithColor`):
  offset (0,-2) in the flipped menu context, blur 2.0, black alpha 0.16.
  Below-stem darkness then matches Puma almost exactly for regular
  titles (File: [18,14,6] vs Puma [17,14,6]).
- Puma's bold app name has a disproportionately stronger shadow
  (below-stem [45,36,16] vs regular [17,14,6], ~2.6x, vs ~1.4x from glyph
  ink mass alone).  Diagnostic caves encoding the title font ID into
  shadow blur/alpha measured the IDs directly: app name = 109, regular
  titles = 100 (struct halfword at HIThemeTextInfo+8, captured at cave
  entry).  The final cave branches on font ID >= 105 and uses alpha
  0.34 for the bold title (Finder below-stem [43,35,15]).
- Cave-instrumentation lessons: inserting words before `mflr r31`
  invalidates the PIC-base constant; branch placeholders must all be
  assigned; the `W[-1]` stfs overwrite trick must not eat a literal
  load.  Two bad candidates crash-looped Finder (recovered from the
  guest `/var/backups` originals; no data lost).
- Iteration without reboot: replacing HIToolbox and restarting Finder
  (`killall Finder`, loginwindow relaunches it) reloads the cave in
  seconds and reproduces reboot metrics exactly.
- Final Tiger HIToolbox MD5 `7b6a7054b51db1995de74becd965c171`
  (orig `8706f99eae369d53192ca61368e5ba71`).  Below-baseline shadow-zone
  error vs Puma: 803 (was 2203 with the previous cave, 3928 with no
  shadow).  Remaining gap is the previously documented 10.1-vs-10.4
  glyph rasterization difference in stem-edge coverage (and a 1 px
  title-layout shift), not the shadow.
- Verified full `deploy.py tiger ...` (with reboot) -> metrics above ->
  `revert.py tiger ...` -> Lucida Grande resolves again (advance
  150.1982, original font MD5 installed, menu bar pixel-identical to
  the native state) -> redeployed final theme.

## Tiger dropdown menu highlights

- The generic Extras control-copy had replaced pxm#4340 ('Menu
  Background Selected') with Puma's white tile.  Tiger draws both
  selected-item and Apple-title backgrounds from that tile, so
  highlighted items were white text on the pinstripe popup
  (invisible), and the Apple icon highlight was wrong vs Puma.
  `build_extras_tiger.py` now builds pxm#4340 from Puma's pxm#2063
  row gradient sampled to 8 rows (solid base (52,108,190)): item
  highlight rows now match Puma's (52,108,190)/(44,97,185)/
  (57,115,193) profile, and the Apple rect matches within a few RGB.
- Selected text titles used Tiger's white pill (black text from the
  HIServices/DataEngine brush table in HIToolbox), while Puma draws a
  blue gradient pill (pxm#2062) with white text.  The per-title tile
  call in `_HIThemeDrawMenuTitleInternal` (image 79 normal / 80
  selected) is now gated by a second header-padding cave: draw only
  for image 80 (tail-call to `__ThemeImageDraw`), return success
  otherwise.  pxm#2062 is transplanted from Puma (Tiger count 1 takes
  Puma img0 blue gradient), and plut#386 entry 32 (selected-title
  text brush) is set white in the merged Extras.  Result: open-title
  pill samples match Puma within 1 RGB ((57,115,193) top,
  (55,111,189) vs (55,112,190) mid), white text on blue.
- Cave2 pitfalls found by Finder crash-loops (recovered from guest
  backups): bc (PC-relative conditional) range is +-32 KB, too short
  from header padding to `__ThemeImageDraw` -- use a 26-bit `b` tail
  call after a local `bne`; and `li r3,0` is 0x38600000, not
  0x38800000 (r4).
- Dropdown testing without reboot: `puma-mouse`/`puma-move`/
  `puma-capture`/`puma-sendkeys` from AquaTeX tools (down at title,
  keyboard Down or posted down-event at item for hover, up at title
  to cancel; warp-only hangs during Puma menu tracking, and
  `puma-move`'s posted up-event ends tracking).
- Final Tiger MD5s: HIToolbox `81d5fe8fdd343e7d594f364979e7efc0`,
  Extras.rsrc `66e95ea91d07124f03d43501f1bf6adf`.  Verified full
  deploy (reboot) -> dropdown/title/Apple/hover pixel checks vs Puma
  -> revert (reboot, original MD5s, Lucida Grande resolves) ->
  redeployed.

## Tiger pattern backgrounds (About/dialogs)

- The About This Mac window background is a pattern brush
  (plut#386 entry 1/5 -> `ppat` PixPat).  Tiger's pattern
  (ppat#2125, rows 240/236) is far fainter than Puma's
  (ppat#2059, rows 255/238/230).  The builder now copies Puma's
  pattern-brush entries (plut#386 entries with a ppat reference,
  plut#387 entries 1-5) together with their `ppat` resources (and
  referenced `pxm#` tiles) into the merged Extras.  About window
  stripes then match Puma's profile exactly (238/230/238/255
  period 4).  Note the About window is drawn by a process that
  caches Extras at boot -- a Finder restart alone did not pick up
  the new patterns; a reboot (as in full deploy) does.
- Brushes 54/55 (MenuBackground/MenuBackgroundSelected) are
  excluded from the pattern copy: their Puma patterns overpaint
  the blue selected-title/item fills (title pill went white,
  item highlight muted to (63,108,151)).  Keeping Tiger's 54/55
  entries/ppats restores the exact Puma-blue highlights from the
  previous section while dialog backgrounds keep Puma patterns.
- Final Tiger Extras.rsrc MD5 `97eff1e5da116ffe7befc7ab2ec0a32c`.
  Verified full deploy (reboot) -> About/title/item/Apple pixel
  checks vs Puma -> revert (reboot, original MD5s, Lucida Grande
  resolves) -> redeployed.

## Tiger push-button text shadow (AppKit cave)

- Tiger removed Puma's `-[NSButtonCell _setTextShadow]` just like
  Jaguar; the Jaguar tool (`tools/patch_appkit_jaguar.py`) wraps
  the two `_drawCenteredVerticallyInRect:` call sites inside
  `drawInteriorWithFrame:inView:`.  On Tiger every title draw
  funnels through `-[NSButtonCell drawTitle:withFrame:inView:]`
  (0x938144D0), so the new `tools/patch_appkit_tiger.py` wraps
  that entry with a PIC cave in AppKit's header padding
  (0x93778280): if the button has no image and a non-zero
  bezelStyle, set `CGContextSetShadowWithColor` on the current
  context, call the original body, then restore the GState.
  Tiger AppKit is now a deploy target (orig
  `f42a2c8b9b95c79a889ed0469b241552` -> final
  `5114d8ff6ec45ce8447dad15d16a8a95`, backup
  `AppKit.tiger-orig`).
- Calling-convention traps found by gdb/micro-traces (each cost a
  crash before it was understood):
  - `drawTitle:` is reached via `objc_msgSend_stret`: at entry
    r3 = caller return buffer, r4 = self, r5 = selector,
    r6 = title, r7-r10 = frame rect; r12 = the IMP address
    itself (Mach-O PIC), which the body copies to r31.  The cave
    saves r3-r12 and restores them (self from saved r4, r12 from
    the stack) before calling the body.
  - The entry word must be replaced with a plain `b`, not `bl`:
    `bl` overwrites LR with `drawTitle+4`, so the cave would
    return into the body instead of the caller.  With `b`, LR
    keeps the caller's return address (in `drawWithFrame:`).
  - The body is entered at +4 (past its `mflr r0`) and stores
    the r0 register as its saved return address, so the cave
    presets r0 to the instruction after the `bl` to the body.
    Computing that with `addi r0,r0,N` silently assembles to
    `li r0,N` (RA=0 means literal zero) -- the body then returns
    to address N.  Preset via r11 instead.
  - PIC stub addresses were first mapped by hand from stub
    disassembly and were mostly wrong (the "msgSend" stub
    actually called `_DisposeSpeechChannel`, the shadow stub
    called `_SetSpeechInfo`, etc.); one candidate hung the
    guest (WindowServer spinning) and needed a pristine restore
    plus VM restart.  Stubs are now verified against the Mach-O
    indirect symbol table (stub index -> undefined symbol):
    msgSend 0x93CBAA40, SaveGState 0x93CB8C40, RestoreGState
    0x93CB8DA0, SetShadowWithColor 0x93CBC9E0, CSCreateDeviceRGB
    0x93CB8EC0, CGColorCreate 0x93CB8B20, CGColorRelease
    0x93CB8740, CSRelease 0x93CB8140.  Real callers confirm the
    `CGContextSetShadowWithColor` register layout (r3 ctx,
    r4/r5 offset words, f1 blur, r7 color).
  - Selector/class cells (`_hasImage` 0xA37B2608,
    `bezelStyle` 0xA37B1184, `currentContext`
    0xA37B0C58, `graphicsPort` 0xA37B0D08, NSGraphicsContext
    cls 0xA37BB7F0) are read through the runtime-fixed
    __message_refs/__cls_refs cells.
- Condition (measured with a bezel-style matrix test app on
  Puma, Jaguar and Tiger): Puma/Jaguar apply the shadow for
  every non-zero bezelStyle tested (1 Rounded, 2 RegularSquare,
  4 ShadowlessSquare, 6 RoundRect, 11 ThickRoundRect, 12
  SmallSquare, 15 Inline) and never for bezelStyle 0 (the
  default, which draws via the NSCell path).  The cave
  therefore gates on `_hasImage == NO && bezelStyle != 0`;
  without the bezelStyle gate Tiger default-bezel buttons got
  a shadow Puma does not have.
- Fit (same test app, "Close" button, mean darkness of the
  rows below the glyph box): offset (0,-2), blur 2.0.  At
  alpha 0.30 the Tiger profile was 29.3/23.2/12.7 vs Puma
  35.9/29.0/15.4 with identical normalized shape
  (1/.79/.43 vs 1/.81/.43), i.e. a pure alpha scale of ~1.23.
  Final alpha 0.37 gives Tiger 34.5/28.0/15.2 (within ~4% of
  Puma; the residue tracks the known Tiger glyph-raster
  difference, including a pre-existing 2px lower title position
  on Tiger).  The Jaguar descriptor cave reproduces Puma's
  fringe exactly (35.9/29.0/15.4) and was re-verified intact.
- Button drop shadows (outside the button) needed no fix: the
  below-pill darkness profile is pixel-identical on Puma,
  Jaguar and Tiger (108/87/65/36/16/8/0 over the six rows
  under the pill edge, then zero), as is the round-rect button
  exterior (no exterior shadow on any of the three).
- AquaTerm preferences on Tiger (patched): Apply/Close pill
  buttons show the text-shadow fringe and their drop shadows.
- Verified full Tiger cycle with the integrated profile:
  revert (boot, original MD5s incl. AppKit, Lucida Grande
  resolves, native matrix fringe ~0 for every style) ->
  deploy (boot, final MD5s verified incl. AppKit
  `5114d8ff...`, matrix fringe present per style, default-0
  clean) and a Jaguar revert -> deploy cycle (final MD5s
  verified, matrix fringe identical to Puma).

## Generalized button shadows: Carbon/HITheme (Tiger cave 3)

- User feedback: the Finder Go-to-Folder dialog (and other
  non-AppKit dialogs) had no button text shadows on Tiger.  The
  AppKit cave only reaches NSButtonCell titles; Carbon HIButtons
  draw through `HIThemeDrawTextBox` instead.
- Jaguar needed no change: its HIServices style records already
  generalize there (TestUI push buttons were 0-diff vs Puma;
  Finder Go dialog Cancel verified shadowed on Jaguar).
- Tiger HIServices-only experiment first: filling only records
  3 (window title) and 4 (push button), leaving the menu
  records that broke the bold app name untouched, gave a weak
  fringe (below-glyph means ~11/0) and, with Puma Ka values
  written into the record float field, a sharp one-row shadow
  (70/11/0 vs Puma 27/22/8).  The record field mapping does not
  reproduce Puma's blur decay, so HIServices stays pristine on
  Tiger and the HIToolbox-wrap route was taken instead.
- FontIDs (verified statically in Tiger HIToolbox and against
  the SDK ThemeFontID enum): `HIPushButton::DrawSelf` defaults
  the textinfo fontID to 105 (kThemePushButtonFont) at
  textinfo+8; window titles are 104/106 via a ThemeWindowDef
  vcall.  Puma window titles measure ~no fringe (1.6/0.3/0.2)
  just like Tiger's, so the wrapper shadows fontID 105 only.
- `tools/patch_hitoolbox_tiger.py` cave 3 wraps
  `HIThemeDrawTextBox` (0x932CBB54) in header padding at
  0x93294500: fontID 105 -> `CGContextSetStyle(ctx,NULL)`,
  `CGContextSetShadowWithColor` offset (0,-2), blur 2.0, alpha
  0.28 (fitted: Go Cancel below-glyph means Tiger
  28.2/21.6/11.0 vs Puma 26.8/22.3/7.6; alpha 0.37 overshot at
  35.7/28.4/14.3), call body, clear shadow, release colour.
  Other fontIDs call the body unchanged.
- Cave pitfalls: the replaced entry word is the body's
  `stmw r25,...`, so entering the body at +4 makes its epilogue
  restore r25-r31 (incl. cave 1's PIC base in r31) from garbage
  stack slots -- first candidate crash-looped Finder inside
  cave 1.  Cave 3 saves r25-r31 in its own frame and restores
  them after every body call, and keeps the caller LR in a
  frame slot (the body overwrites the usual 8(r1) slot).
  CG entry points are reached through HIToolbox's own
  __picsymbolstub1 stubs (verified via the indirect symbol
  table); literals are loaded PC-relative via r11.
- Verified: Finder Go dialog Cancel shadowed on Tiger after
  deploy (fringe above), menu bar pixel-identical to the
  pre-cave3 deployed build (0 diff outside the cursor),
  AppKit bezel matrix unchanged, full Tiger revert -> deploy
  cycle (original/final MD5s verified incl. new HIToolbox
  `81519c9f7ddd49a58ab78ccfc0c22947`).  Jaguar Go dialog
  re-verified shadowed (visual fringe; the +2/+3 rows are
  confounded by Jaguar's pill-face gradient, +1 row 19-31 by
  background choice); no Jaguar profile change.

## Tiger inactive/active window titlebars pixel-matched (Extras tiles)

- Tiger draws pxm# titlebar art opaquely (`__ThemeImageDrawMultiple`
  ignores the image alpha for colour; verified earlier with an
  alpha-128 red tile), while Puma composites semi-transparent
  premultiplied art over its per-window base.  The previously
  deployed rendered tiles (V7) were extracted with a wrong window
  offset: cap cols 0-11 contained outside-window/shadow pixels and
  a baked-in dimmed close button, and the fill phase was off.
- Empirically (diagnostic Extras swaps on the Tiger guest, Mail
  modal + TextEdit doc + Finder Info windows vs Puma captures):
  Tiger draws each 24 px cap image unflipped at both window sides
  and only the outer 12 px survive (the fill tile overdraws the
  inner half).  Cap tiles are therefore split constructions:
  cols 0-11 from Puma's left-cap crop, cols 12-23 from its
  right-cap crop, alpha forced opaque.  2004-class crops come from
  Puma's Mail window (inactive) and the test-app windows (active;
  identical across doc/modal classes); 2267-class from the Puma
  test-app doc window.  Tiger TextEdit/Mail both draw through the
  2004/2005 pair, so those tiles cover doc windows on Tiger too.
- Fills: per-phase medians of Puma's rendered fill strip.  Puma's
  base has a width gradient (doc fill row 0: 217 -> 202) that an
  8 px tile cannot reproduce; centre-segment medians keep the
  error to ~0-2 at window centre (caps exact-pixel).
- Util-window pieces (2216/2217/2210/2208) are opaque stripe art
  in Puma, identical active/inactive; they now transplant the
  Puma source art for every state instead of rendered crops.
  Verified exact (0 diff) on a Tiger Finder Info window vs the
  Puma utiltext capture.
- Verified on Tiger (manual Extras swaps, HIToolbox unchanged):
  inactive Mail left cap cols 0-7 and right cap cols 12-23 exact
  0 diff vs Puma Mail clean; fill centre medians within 0-2;
  active Mail left/right caps exact vs Puma doc-active; active
  fill centre within 0-2.  Known residuals: fill gradient at
  window edges (inherent to an 8 px tile), inactive traffic-light
  circle edges ~1 px / glyph spots (separate button pieces,
  unchanged from the deployed build), and AppKit-drawn active
  titlebars (TextEdit) get the HITheme blue active tile rather
  than Puma-on-Mac OS X 10.1's grey 4330-stripe Cocoa active
  titlebar (different draw path; pxm#2004 s0 is shared).
- Full Tiger revert -> deploy cycle re-verifies MD5s incl. new
  Extras `8029b549c81f3df53e0ebd83c75b7458`.

## Jaguar titlebars: rendered tiles over the darker Jaguar base

- Jaguar composites premultiplied titlebar art over its own base,
  which is ~8 counts darker than Puma's (test-app doc fill row 0:
  Jaguar 188 vs Puma 208 with transplanted art), so Jaguar
  titlebars rendered too dark with the plain transplant.
- `tools/build_extras.py` now overrides pxm#2004/2005/2267/2268
  with the same opaque rendered tiles as the Tiger builder
  (split-construction caps, median/centre fills; Jaguar draws
  caps unflipped at both sides with only the outer 12 px
  surviving, exactly like Tiger).  Util pieces keep the generic
  Puma source transplant (opaque stripes, already exact).
- Verified on Jaguar (manual Extras swap): inactive doc caps
  exact vs Puma Mail crops, fill centres within ~2; active doc
  caps exact vs Puma doc-active (left cols 0-11, right cols
  12-23), fill within ~1-2; Finder Info util stripes exact
  ([238,255,238,230] + 115 border).  Untitled Carbon doc windows
  get a compact 15 px titlebar on Jaguar vs 22 px on Puma
  (WindowDef behaviour difference, not artwork; left as-is).
  Modal windows draw through the 2004 pair on Jaguar, so their
  edge gradient matches the Mail-tile compromise (centre exact).
- Full Jaguar revert -> deploy cycle re-verifies MD5s incl. new
  Extras `f9921df6ad8fa5fa91688e800ce3a416`.

## Clock menu-extra spacing (measured, Tiger-only residual)

- Measured with all guests set to the same displayed string
  ("Thu Apr 10 10:26:00 AM"): Jaguar glyph-group positions match
  Puma within 1 px, including the pre-AM/PM gap (5 px).  Tiger's
  digit advances also match Puma exactly (relative group starts
  identical through the seconds), but the space before AM/PM is
  12 px vs Puma's 5 px (+6), and the whole clock block is wider.
  Replacing Tiger's com.apple.MenuBarClock plist (v2) with Puma's
  v1 contents does not change it, so the expansion happens in
  Tiger's text layout of the transplanted Puma Clock bundle
  (likely justification/space expansion in ATS), not in prefs.
  Left as a known Tiger residual (cosmetic, 6 px); Jaguar exact.
- Tiger Finder.rsrc PNGs assessed (197 resources: toolbar/sidebar
  glyphs, view/status icons): the rendered Tiger Finder window
  already shows flat Puma-style icons via the Extras transplant;
  remaining PNGs are internal glyphs with no clear 1:1 Puma
  counterparts (Puma uses .icns files + Localized PICTs, Tiger
  uses Finder.rsrc PNGs).  No transplant done; visual match is
  carried by Extras + the .icns file targets above.

## Tiger Dock pinstripes (Puma patterns via code cave)

- Tiger's Dock replaced Puma's translucent pinstriped background
  with a flat fill (white alpha 0.4 + white edge overlays + black
  edge shading at 0x12e34/0x130cc/0x1326c in the background draw
  function).  `tools/patch_dock_tiger.py` mirrors the Jaguar
  patch: Puma PDF textures rasterized to PNGs, a PPC cave
  (tools/dock_cave_tiger.c, compiled for Tiger Dock's stubs)
  injected as a new __PUMA segment at 0xAC000, and the three
  fill sites redirected (main -> fill_middle, inner overlay ->
  nop, highlight -> fill_overlay2).  The cave calls
  CGPatternCreateWithImage directly (identity transform, 8px
  steps) instead of Jaguar Dock's internal helper.
- Orig binary MD5 `efc65a85f226b722df9b6c6eb43b7991`, patched
  `ff81d136ddf78710ff66ad16f9682484`; textures MD5s identical to
  Jaguar's.  Verified manually on the guest (Dock renders
  pinstripes, stable) and after a full Tiger revert -> deploy
  cycle through the new DOCK_BUNDLE_TIGER bundle target.
  Note: deploy bundle backups are uncompressed tars (`tar -cf`);
  a gzipped backup breaks guest tar extraction in revert/deploy.

## Tiger Finder icon (CoreTypes + Dock finder.png) and icon-cache clears

- The Dock's Finder item icon comes from the Dock bundle's own
  `finder.png` (not Finder.app's Finder.icns), and the sidebar
  Home icon from CoreTypes HomeFolderIcon.icns.  Replacing only
  Finder.app Finder.icns (previous commit) left the Dock icon
  Tiger-original; verified by template matching the Dock cell
  against Puma/Tiger icon renders.
- `tools/patch_dock_tiger.py` now also installs finder.png: the
  Puma Finder icon from Finder.icns (iconutil 128px render,
  per-channel colour-corrected +13/+17/+12 to undo iconutil's
  darker/bluer synthesis).  Pixel-compared against Puma's own
  Dock capture (interior meanabs): iconutil-128 11.6, corrected
  10.4 (chosen), Lanczos-128 21.6, direct-32 24.9, extracted-48
  23.5 (alignment-fragile).  Literal 0 is unattainable across
  the 32->48 (Puma) vs 128->48 (Tiger) resampling paths.
- New Tiger targets: CoreTypes FinderIcon.icns and
  HomeFolderIcon.icns replaced with Puma Finder.icns/home.icns
  (fetch_puma.py now also fetches home.icns; also repaired a
  corrupted checks tuple in fetch_puma.py from the earlier
  icons edit).  CoreTypes TrashIcon.icns is NOT replaced:
  Puma's delete.icns is a prohibition sign, and the Dock trash
  (bundle trashempty.png mesh basket) already matches Puma.
- Both deploy and revert install scripts now clear
  /Library/Caches/com.apple.dock.iconcache.* — without this the
  Dock keeps showing transplanted icons as the old artwork
  after revert (and vice versa).
- Verified after a full Tiger revert -> deploy cycle: Dock
  Finder icon = Puma (interior diff 10.2 vs Puma Dock capture,
  deterministic), sidebar Home icon = Puma flat house.
- Clock follow-up investigation: the transplanted Puma Clock
  bundle draws via AppKit attributed strings (no direct ATSUI/CG
  calls in its PIC stubs; -[MBCView drawRect:] at 0x24b0 sends
  ObjC messages only).  Tiger's measurement of the time string's
  trailing space is wider than Puma/Jaguar's, which is where the
  +6px AM/PM gap comes from; there is no isolated padding
  constant to patch without fully resolving the bundle's PIC
  selector dispatch.  Left as a documented Tiger residual
  (Jaguar clock spacing is pixel-exact vs Puma).

## Tiger titlebar translucency (supersedes rendered-tile titlebars)

- Rendered opaque titlebar tiles (V25) were replaced by Puma's original
  premultiplied pxm# source art for 2004/2005/2267/2268 (active = Puma
  state 0, Tiger inactive states = Puma state 1, alpha ~191) and util
  pieces 2210/2216/2217/2208.  Tiger composites them over the desktop
  once the window is alpha-capable, giving genuinely rounded corners and
  translucent inactive titlebars.
- AppKit (`tools/patch_appkit_tiger.py`) now forces every NSWindow /
  NSSurface non-opaque: `__NSSetWindowOpacity`, `-[NSSurface setOpaque:]`
  and `-[NSSurface _createBackingStore]` pass opacity 0 to
  `CGSSetWindowOpacity`, `-[NSWindow setOpaque:]` keeps its internal flag
  clear, and `-[NSWindow isOpaque]` returns 0.
- HIToolbox (`tools/patch_hitoolbox_tiger.py`) forces
  `HIWindowFrameView::RecalculateStructureKind` to structure kind 0
  (standard Aqua frame) instead of kind 1/2 (Metal/unified-toolbar).
  Carbon toolbar windows including Finder then use the shared
  2004/2005 titlebar art (22 px translucent rounded strip) with the
  pinstriped toolbar instead of the opaque Metal gradient.  Verified on
  Tiger: active Finder titlebar rows exactly match Puma pxm#2005 state 0
  (255,255,241,234,...), inactive rows show premultiplied alpha 191
  blended over the desktop (e.g. 202,212,229 over blue desktop), rounded
  corners preserved, toolbar pinstripes 250/255/250/233.
- Standard Carbon/Cocoa document windows were re-verified previously:
  active/inactive caps and fill match Puma's source art within the
  wallpaper-difference residual.  No alphaInfo word patch is needed:
  `IsThemeDataOpaque` already selects alpha-capable rendering when pxm
  alpha < 255.

## Tiger security update (Dec 2026) compatibility notes

- Updated Tiger originals: HIToolbox `b5ef577a795a6989822ff13f308caf1f`
  (text VAs +0x12000), HIServices
  `72767d454338161b416698ff3d23b94e` (+0x1000), AppKit
  `fc21c17e608a4e81d9fc995e9340b76e` (+0x12000, recompiled), CoreGraphics
  `6bea71e715a5cf9a419174f49b940191` (CG entry points moved ~-0x100).
  HIToolbox cave 1 constants were updated to the new CoreGraphics VAs;
  patch tool MD5s updated accordingly.
- Final Tiger artifact MD5s: HIToolbox
  `cad909c19364756d44941c20b5b6a6aa`, Extras
  `02efab5b0a3d21a3b5f0dad86bc131ff`, HIServices
  `72767d454338161b416698ff3d23b94e` (pristine), AppKit
  `faa295b4e5a295aa67953dec982c6f21`, LucidaGrande
  `3e08d1a34a58508f1e13d2a1986a7578`.
- Do NOT delete `/Library/Caches/com.apple.ATS` or its `.fcache`/`fonts.db`
  repair caches in deploy/revert: after the security update a cold boot
  with those caches missing spins forever in ATS/WindowServer.  Deploy
  copies LucidaGrande without `-p` and revert touches the restored font
  so ATS sees fresh mtimes.
- Security-updated Tiger boot can take ~5+ minutes under Spotlight/mds
  load.  Deploy/revert install timeouts raised to 300s and SSH reboot wait
  default raised to 720s (15s per SSH probe).

## Jaguar window corners: rendered titlebar tiles broke the radius

- Symptom: Jaguar document windows (active and inactive) had square dark
  notches at the top corners and a blue-shifted titlebar tone vs Puma.
- Cause: `tools/build_extras.py` overrode pxm# 2004/2005/2267/2268 with
  "rendered" cap/fill tiles extracted over a blue desktop.  Those tiles
  are opaque everywhere (alpha 255) with desktop-blue RGBs baked into the
  corner pixels, so the rounded corners rendered as small square notches.
  Puma's and Jaguar's stock tiles for these IDs are pixel-identical
  (verified: 0 differing pixels, both states), so they never needed a
  transplant.
- Fix: dropped the rendered-tile override; Jaguar Extras keeps the direct
  Puma copies.  New Jaguar Extras MD5 `e1f880c0fcd885c71327bfc34fc6cd89`
  (was `f9921df6ad8fa5fa91688e800ce3a416`); `deploylib.py` final MD5
  updated.  Verified live on the Jaguar VM and after a full
  `deploy.py jaguar` cycle: active and inactive corners smooth, titlebar
  neutral Puma grey.

## Pressed default push button (Tiger and Jaguar)

- Symptom: on both Tiger 10.4.11 and Jaguar 10.2, pressing a pulsing
  default button (e.g. AquaTeX prefs "Save") rendered the same light blue
  as a held normal button (e.g. "Cancel"), whereas Puma renders a held
  default button dark blue with a dark navy rim.  (An earlier version of
  this entry claimed Jaguar was already correct; that verification used
  screenshots taken after mouse release because the Puma/Jaguar SSH shell
  waited on background jobs.  Re-tested with truly asynchronous holds,
  Jaguar is wrong in the same way as Tiger.)
- Cause (shared): AppKit's rounded-bezel routine fetches theme images by
  (kind, part, tint variation).  Part 1 maps to Puma pxm frame 3 (dark
  pressed), part 2 to frame 1 (light pressed/pulse); the first fetch pair
  in the default-button pulse path is hardcoded to part 1, the second
  pair uses the computed `state`.  A held normal button resolves to
  part 2 (light, correct), but a held default button also ends up drawing
  part 2 / the light pair: on Tiger the default-pressed branch drew
  part 1 and then overpainted it with part 2; on Jaguar the main-thread
  pulse path phase-selects/blends toward the light second pair for a held
  default button.  Simple resource remapping cannot fix this alone,
  because then held normal buttons would turn dark as well (an earlier
  Tiger-only reorder `[0,3,2,3,1]` did exactly that and was wrong for
  "Cancel").
- Fix (Tiger): `tools/build_extras_tiger.py` keeps both pressed states in
  their own slots, `PUSH_STATES = [0, 1, 2, 3, 3]` (slot 1 = Puma frame 1
  light, slot 3 = Puma frame 3 dark; new Tiger Extras MD5
  `02efab5b0a3d21a3b5f0dad86bc131ff`), and `tools/patch_appkit_tiger.py`
  redirects the pulse path's second-pair fetches (`0x93823C70` caps /
  `0x93823C84` fill) through cave entries that force part 1 unless the
  tint variation is 7 (inactive), so the dark art is not overpainted
  light for a held default button, while a default button merely paused
  (variation 7) while another button is pressed keeps part 0 and renders
  light unselected like Puma.  (An unconditional `li r4,1` at the two
  `mr r4,r29` sites fixed held Save but turned the paused Save dark
  gray; the conditional cave fixes both.)  New Tiger AppKit MD5s:
  `98af49a6491edbd5e52c4c258f4747fc` (VM build) and
  `a5d2b1180345a7d340f110c99b32f1e2` (real-Mac build).
- Fix (Jaguar): `tools/patch_appkit_jaguar.py` (existing text-shadow cave
  tool) additionally redirects the pulse path's second-pair fetches
  (`0x93105B10` caps / `0x93105B24` fill) through cave entries C/D, which
  force part 1 whenever the tint variation is not 7 (the inactive/gray
  variation).  The heartbeat thread's cache-building path is untouched,
  so the unpressed default pulse still animates; normal buttons use the
  simple path and are unaffected.  New Jaguar AppKit MD5
  `c343ba672eb9a54d21fbac72abbb8eba` (was
  `57e878b4ad000168aff75b3e9391d285`); Jaguar Extras unchanged.
  `scripts/deploylib.py` updated for all of the above.
- Verified live on the Tiger and Jaguar VMs with NSButton probe windows
  and AquaTeX prefs: held Cancel matches Puma's light-blue pixels
  exactly, held Save matches Puma's dark-blue pixels exactly, and Save
  while Cancel is held matches Puma's light unselected pixels exactly
  on both systems; unpressed default pulse, normal buttons, and
  inactive-window appearance are unchanged.

## Tab view tabs (Tiger)

- Symptom: NSTabView tabs on Tiger (patched) rendered as flat segmented
  pills side by side with no overlap and no raised selected tab, whereas
  Puma (and Jaguar) render raised overlapping tabs with the selected tab
  in front, taller, blue.  (AquaTeX's prefs tab row is left-aligned by
  its `_layoutTabs` nudge on every OS; the OS default is centered tabs.
  The shape/geometry difference is separate from that alignment trick.)
- Cause: Tiger's AppKit tab drawing changed from the Puma/Jaguar style
  to segmented tabs: `_drawThemeTab:withState:inRect:` passes theme
  kind 138 (SegTab resources) instead of 106 (Foreground Tab) / 107
  (Secondary Tab), with different fetch subfields and a third
  separator fetch; `_tabHeight` caches `_endTabWidth` 9/8/7 instead of
  12/10/12, `_maxOverlap` 0 instead of 5, and `_tabHeight` 24/20/15
  instead of 25/19/25.  The tab artwork itself is identical across
  releases (same pxm geometry); Tiger's fetch table still contains the
  kind 106/107 entries.
- Fix: `tools/patch_appkit_tiger.py` changes the tab kind base in
  `_drawThemeTab:withState:inRect:` from 138 to 106 (two sites),
  restores `_tabHeight`'s constants to the Jaguar values, and redirects
  the three tab-image fetches through cave entries that pass
  Jaguar-style arguments (subfield 0x200; variation 1 for foreground,
  0 for secondary; third fetch reuses the caps image).  New Tiger
  AppKit MD5s: `1753e3c312bafe74e208e38969bb1ce8` (VM build) and
  `13fe14f30dba4bffc7c503f63a320cc0` (real-Mac build); Extras
  unchanged (tab resources were already identical; Tiger's extra
  SegTab resources are simply no longer used by NSTabView).
- Verified live on the Tiger VM (NSTabView probe window and AquaTeX
  prefs): tabs are now raised and overlapping with a blue selected tab
  in front like Puma; tab rects measured at runtime match Jaguar's
  x/widths/overlap exactly (92/180/271, widths 93/96/57 for the probe
  labels, overlap 5).  Button fixes re-verified unaffected.
- Follow-up (rect + pane border + continuous tabs, Tiger
  VM-verified against Puma, MD5s below):
  `_tabRectForTabViewItem:`'s +/-4 adjustments are zeroed for top
  tabs and a cave wrapper subtracts Tiger's stored 5px rect-y
  (4px for the selected tab, whose Jaguar rect sits 1px lower;
  selected state read from the item's +0x1C ivar).
  `_drawBorder:inRect:` is intercepted for top tabs with a cave
  drawing the Jaguar-style border: pane fill tiled window-aligned
  from Tab Pane Fill (kind 109 subfield 0x2000) with per-band CTM
  flips (NSColor patterns tile in device space, upside-down vs an
  upright NSImage draw), clipped to fillRect; kind-109 side/horiz
  slice shadow strips plus 21px corner pieces on all four sides;
  Tab Pane Bar (kind 108 caps+fill) across the tab-bar rect with a
  CTM flip around the bar centre.
  `_drawThemeTab:withState:inRect:` is intercepted for top tabs
  (caveJ): left/right caps are drawn full-image at rect.y-2 (kind
  106: 28x27 selected, kind 107: 24x25 unselected - the kinds have
  different natural sizes), then the fill is drawn as an NSColor
  pattern fill over (rect.x+capW/2, rect.y+adj, rect.w-capW,
  imgH-2-adj) with CGContextSetPatternPhase (phase words in
  r4/r5, not FP regs) calibrated per kind so the tile outline row
  lands on the fill top and tile columns align to the fill left
  edge (Puma tile0 is at fill.x); the fill rect starts at the
  outline row because Tiger's pattern fill renders tile rows 0/1
  (alpha 2/19) dark instead of near-transparent.  No label draw
  in caveJ: NSTabView draws labels itself after `_drawThemeTab:`
  (drawing our own on top doubled the text), originally called
  clipped to the title rect - that painted Tiger's segmented
  background inside the clip (grey box behind labels, cap seams),
  so the original is now only called for non-top tabs.  Tiger
  title rects sit 2px low vs Puma (y=9 vs 7 at font 11):
  `_labelRectForTabRect:forItem:`'s top-tab offset double (2.0 at
  PIC+0x63A0) is patched to load the adjacent 4.0 literal at both
  sites (0x939960AC, 0x9399612C), moving every top-tab label up
  2px to the Puma position.  Reference captures must come from
  Puma itself (TabProbe launched via a bundle + `open`: an
  SSH-launched 10.1 app hangs in `[NSWindow setTitle:]`, and
  Puma's tabs are pixel-identical to Jaguar's).  Pattern-phase
  calibration in the flipped tabview CTM was measured with a
  flipped-view probe replicating tabwin's exact frame:
  outline offset = (13 - phaseY - rectY) mod 27 for kind 106.
  The sub-calls need explicit r12 PIC presets (tabRect TU
  0x93996820, drawThemeTab TU 0x93996A00) with the LR-preset
  return address computed after any intervening load_abs;
  caveJ's own selector loads are r12-relative to the
  _drawThemeTab anchor.  Cave space is again exactly full
  (3120 bytes): shrinkages used were tile bands via the shared
  `drawslice` subroutine (frame slots, never callee-saved regs
  -- drawRect keeps `self` in r29 across `_drawBorder`, clobbering
  it crashed with "-[NSImage _hasTabs]"), float tile loop
  compare, immediate shadow constants, corner slot reuse, a
  shared `fetch_kind` subroutine for the kind-108/109 fetches,
  and dropping caveH's r3/r5 saves (volatile regs).
  Probe window pixel diff vs Puma: ~99k before the border work,
  7,602 with segmented tabs (vs Jaguar), 7,662 with the final
  continuous tabs (active window; remaining is stock Tiger
  text-selection colour ~1.5k, text/cap AA rounding vs Puma,
  and ~200px of bottom-strip AA).  Known limitation: caveJ has
  no key-window check (inactive windows draw active-style tabs)
  to fit the cave.  New Tiger AppKit MD5s:
  `a394b224568b020e7e5fedbdafe3f765` (VM build) and
  `05a9d6040db8e2ddabc66a3fb8735b69` (real-Mac build).  NOT yet
  deployed to the real Mac (VM-only until explicitly approved).
- Follow-up (System Preferences Network hang fix, Tiger VM-verified):
  the `caveI_orig` fallback (non-top-tab views) preset the LR return
  address as `mflr r11; addi r0,r11,16` but with the `lwz r11` save
  trimmed there is no instruction between the `addi` and the
  `bl _drawBorder+4`, so the original body returned 4 bytes past the
  `b caveI_done` — straight into `drawslice` (0x9378ab28), spinning
  there when System Preferences drew its non-top tab view (Network
  pane stuck on "Loading Network...").  Offset fixed to `+12` in
  `caveI_orig` (and the same pattern in `caveJ_doorig`, previously
  landing on the `b caveJ_exit` by accident).  The caveI tile loop
  also got a hard 1024-iteration cap and an unordered/NaN exit as a
  safety belt (no behaviour change for normal rects).  Same MD5s
  updated: `5ff3ce63a7e27c567d4f433496034591` (VM build),
  `d0250518f0e3846989b54f02252be3e6` (real-Mac build).
- Tab strip pixel match vs Puma (Tiger VM-verified, iterative):
  - `slwi_word`/`srwi_word` helpers had MB/ME swapped, so `var*4`/`var*2`
    shifted the wrong way and every tab used unselected cap/fill sizes
    (caps 3px high, fill/cap edges off).  Fixed the RLWINM encodings
    (slwi: SH=n, MB=0, ME=31-n; srwi: SH=32-n, MB=n, ME=31).
  - caveJ rewritten (v3): instead of NSColor pattern colour/phase, draw
    each tab from the theme images through `drawslice`: left cap half
    (src 0..half at rect.x) and right cap half (src half.. at
    rect.x+w-half), full image height at top=rect.y-var, then an 8px
    tiled fill (8x27 selected / 8x25 unselected, full height including
    alpha rows) from rect.x+half to rect.x+w-half.  This matches Puma's
    alpha compositing and removes the pattern-phase stalls.
  - caveI bar: kind-108 caps are 1px columns at bar.x and bar.x+w-1
    (not a 2px stretched strip) and the 8x10 fill is tiled 8px from
    bar.x+1 to bar.x+w-2 with tile col0 at bar.x+1 and full 10 rows
    (rows 6..9 are the alpha shadow), not stretched across w-4.
  - Both tiled fills share a `tileslice` subroutine (r3=image, start in
    0x120, end in 0x124; last partial tile clipped; NaN/unordered exit),
    keeping the cave at 3120 bytes (8 bytes free).
  - Probe window diff vs Puma: 6,665 (after shift fix) -> 4,657 (caveJ
    v3) -> 2,705 (bar tiling).  All tab-area pixels outside the label
    glyph rows (y 708..721) are now identical to Puma (caps, fill, pane
    border, tab bar).  Remaining diff: stock Tiger selected-text colour
    1,530 px (Tiger `[NSColor selectedTextBackgroundColor]` =
    (0.7098,0.8353,1.0) blue vs Puma's grey (0.76,0.76,0.76), measured
    on both VMs), tab-label glyph AA ~700 px (Tiger vs Puma Lucida
    Grande rendering), and 475 px of border shadow strips/corners, mostly
    +-1 rounding from stretching the 8px-wide kind-109 slices plus a
    few transition rows at the corners (max 46 on ~16 px).
  - New Tiger AppKit MD5s: `bfc72fa22f39834f1f5ff60167a4309f` (VM
    build) and `650c6ec24d2d4e57ec756ca25da4a138` (real-Mac build);
    `deploylib.py` TIGER_VARIANTS/TARGETS_TIGER updated.  Deployed to
    the real PowerBook G4 on user approval; installed AppKit MD5 and
    post-reboot health verified.
- Inactive tab colors + Finder toolbar padding (Tiger VM-verified):
  - Puma's inactive tab art comes from theme variation 7 for the
    selected kind-106 tab and the kind-108 tab bar; unselected kind-107
    stays variation 0.  The inactive selected fill also uses theme
    part 3 (pxm#2399, not part 0 pxm#2411), fixing 1-4 level gray
    column variations.  caveJ/caveI compute variation from the NSView
    window ivar (+0x30), NSWindow flags (+0x70 bit 0x08000000) and
    NSApp+0x34 bit 0x20000000 (NSApp global at 0xA3789078, reached
    with slide-safe load_abs in caveI and r12-relative in caveJ).
  - Live key changes: NSTabView -_windowChangedKeyState invalidated
    only _themeTabAndBarArea (Tiger's segmented tab strip, excluding
    the Puma-style bar), so the selected tab updated but the bar kept
    its old color.  Patch the final setNeedsDisplayInRect: call
    (0x938A6E90 selector cell -> 0xA37C2EC4 setNeedsDisplay: at
    0x938A6E98 lswi -> li r5,1) to setNeedsDisplay:YES; both bar and
    tabs now repaint on key change.  Cave moved to 0x9378A26C (the
    full header zero run 0x126c..0x1eb0; 3140 bytes, 12 free).
  - Verified: active probe diff vs Puma 2705 px (unchanged), inactive
    probe diff 2700 px with all tab art/bar pixels exact (remaining is
    stock selection color/text AA and border shadow rounding); live
    active->inactive and click-title active transitions match Puma.
  - Finder top toolbar padding: HIToolbarView::LayoutChildrenSelf
    places item views at bounds.y (row-start y), leaving 1px above the
    buttons and 6px below in the 31px pinstriped toolbar band.  A new
    HIToolbox header cave at 0x932A6900 adds 2.0f to the row-start y
    stored at 0x93302C0C (`stfs f0,0x54(r1)`), centring the Finder
    toolbar buttons (3px above / 3px below incl. shadow).
  - New Tiger AppKit MD5s: `a03ed922b0de1214393f0134d0efe6e4` (VM
    build) and `8ced7011131f5830f3cd3b70750cf76e` (real-Mac build).
    New Tiger HIToolbox MD5s: `d81bd900320d0a282fa9310ea27292eb` (VM)
    / 7c8ad4850b1b5b79964337c370a58510` (real).  `deploylib.py`
    TIGER_VARIANTS/TARGETS_TIGER updated.
  - Revert script test: ran `scripts/revert.py tiger` on the Tiger VM.
    It correctly refused when the VM was missing two legacy backups
    (MDSearchBar-1/6), then after restoring pristine backups it
    restored all files, rebooted, and verified every pristine MD5
    (`REVERT_OK`); deploy re-applied the theme afterwards.
  - Deployed to the Tiger VM and the real PowerBook G4 on user
    approval; installed MD5s verified (VM AppKit `a03ed922...` /
    HIToolbox `d81bd900...`, real AppKit `8ced7011...` / HIToolbox
    `7c8ad485...`), post-reboot health clean, and the real Finder
    toolbar padding confirmed centred.
  - Reboot-wait bug found via real-Mac revert: `reboot_and_wait` ran
    `/sbin/shutdown -r +1` in the foreground (it blocks until shutdown,
    so the SSH command timed out after 15s), then `wait_up()` immediately
    reconnected during the 60s notice window and reported "Guest is back
    up" before the machine actually went down; revert.py returned and
    verified pre-reboot, so the real Mac appeared not to reboot.  Fix:
    run shutdown in the background with stdio redirected, wait for SSH
    to actually fail (new `WAIT_DOWN_TIMEOUT`, default 180s) before
    calling `wait_up()`.  Verified on the Tiger VM: reboot_and_wait took
    ~105s with `kern.boottime` changed; full `revert.py tiger` then
    restored, rebooted itself, and verified pristine MD5s (load 1.32).
- Pressed-tab art + post-switch stale-band fix (Tiger VM-verified):
  - Pressed tab: NSTabViewItem's state ivar (+0x1C) is 0=selected,
    1=unselected, 2=pressed.  Puma's `_drawThemeTab:withState:inRect:`
    uses kind 106 for state 0 and kind 107 for states 1/2; part 0 for
    unselected, part 2 for pressed (Secondary Tab pressed art, pxm#2400/
    2413 state 1: 193 grey vs 213 normal) and variation 0; inactive
    selected uses part 3/variation 7.  The earlier caveJ mapped states
    1/2 to the same unselected art, so pressing or dragging a tab header
    never drew Puma's pressed tab.  caveJ now sets var=(2-state)>>1
    (selected geometry 1, unselected/pressed 0) and part=state&2 in
    scratch slot 0xF8; caps and fill fetches take part from 0xF8
    (inactive selected fill still overrides to part 3).  Verified on the
    Tiger VM: a held unselected tab and a dragged tab (same-tab drag;
    Two->Three drag) darken the pressed tab with Puma's pixels (192/193
    levels), the old pressed tab returns to normal when the pressed item
    moves to Three, and pressing the selected tab leaves it unchanged.
  - Stale 2-row band after switching: kind-106 selected tab art is 27px
    tall but `_tabRectForTabViewItem:` returned h=25, so
    `_setNeedsDisplayForTabViewItem:` invalidated only 25px and left the
    bottom two rows of the old/new selected tab art stale at the tab
    strip after release.  caveH now checks its caller LR (0x938A3320)
    and expands the returned rect height by 2px only for that caller
    using the float 2.0 literal at 0x93DBCAF4; direct calls (layout,
    labels, hit-testing) still get h=25.  A direct-call rect probe
    confirmed h=25 and the invalidation path repaints the full 27px art.
    Clicking Two after One now equals a freshly opened TwoProbe
    selected-Two window exactly (0 px difference in the probe crop),
    and a One->Two->Three->One click sequence ends identical to the
    initial capture (0 px difference); the stale rows now match Puma.
  - PIC-anchor fix: r12 is not preserved across the body call in caveH
    (objc_msgSend clobbers it inside `_setNeedsDisplayForTabViewItem:`),
    so caveH saves r12 at 0x50(r1) and addresses the 4.0/5.0/2.0
    literals relative to that; caveJ_orig still uses the `_drawThemeTab`
    r12 anchor.  Non-top tab fallback verified with an
    NSLeftTabsBezelBorder probe (no crash/hang).
  - Probe diffs vs Puma: initial and clicked Two tabs region 362px (same
    as before; tab-label glyph AA residual only), pane border 60px, pane
    interior 703/752px (text AA), pressed held/drag states match Puma's
    pressed art pixels (cursor overlays account for the remaining diff
    in cursor-inclusive Puma captures).  Other static residuals
    unchanged (titlebar tone/glyph AA, selected text colour,
    border-shadow rounding).
  - New Tiger AppKit MD5s: `1ef1c8bdce512eb502fe02f250305c5e` (VM build)
    and `213599672ee898320f9e176d67fa20ac` (real-Mac build);
    `deploylib.py` TIGER_VARIANTS/TARGETS_TIGER and
    `patch_appkit_tiger.py` OUTPUT_BY_INPUT updated.  Deployed to the
    Tiger VM only; real PowerBook G4 left on the previous user-reverted
    pristine AppKit (no deploy without approval).

## Tiger first-boot-after-deploy CPU storm / intermittent hang

- Symptom: right after `deploy.py tiger` (from a clean snapshot), the first
  boot intermittently stalled for minutes at the "Starting Mac OS X…"
  splash / grey Apple logo with 99% sys CPU, load 7–9, WindowServer burning
  tens of seconds of CPU, and SSH banner timeouts.  Repeated cold reboots of
  the exact same installed files (10/10) were healthy.  Spotlight was ruled
  out (`mdutil -i off /` before install still pegged with `mds` idle), as
  was a single patched binary (stock AppKit/HIToolbox/Extras still pegged).
- Cause (timing/I/O race): abrupt `shutdown -r now` immediately after
  replacing ~40 MB of mapped system frameworks/bundles and clearing caches
  under QEMU's emulated ATA/HFS+ stack; daemons are killed mid-flush and
  the next boot spends minutes recovering journal/prebinding state while
  loginwindow starts.
- Deploy/revert script fix:
  - `deploylib.Remote.reboot_and_wait` uses graceful
    `/sbin/shutdown -r +1` instead of `shutdown -r now`, so launchd and
    daemons exit in order and flush the HFS+ journal.
  - `PRE_REBOOT_SETTLE` (default 30s) idle window + second `sync` before
    reboot (`deploy.py`, `revert.py`).
  - `SPOTLIGHT_DISABLE_LINES` / `DYLD_PRECACHE_LINES` in `make_install_script`
    pause Spotlight indexing during install and refresh prebinding where
    `update_dyld_shared_cache` exists; Spotlight is re-enabled only after
    post-boot MD5 verification and `post_boot_health_check` (load average
    monitored twice, warns if >= 3.5).
  - Skip copying individual files already at the target MD5, reducing
    needless disk churn on repeated deploys/reverts.
- Verified: 4/4 consecutive `deploy.py tiger` cycles from clean snapshot
  completed with `NO-WARN`, post-boot 1-min load 2.2–2.88, Clock visible,
  LucidaGrande stock, titlebar translucency and pressed-button dark blue
  intact.  (Before the graceful-shutdown change, 2 of 4 cycles hung/pegged.)

## Software Update crash, Clock black bars, button pulse (later Tiger fixes)

- **Software Update crash** (`EXC_BAD_ACCESS` in
  `CGContextSetShadowWithColor` / `CGColorGetAlpha` at `0xffffff2b` from
  AppKit's button-text shadow cave): `STUB_COLOR_CREATE` in
  `tools/patch_appkit_tiger.py` was `0x93CCCAA0` (NewSpeechChannel stub)
  instead of `0x93CCAAA0` (`_CGColorCreate`).  Calling the wrong stub made
  `CGColorCreate` return `-241` as a bogus `CGColorRef`.  Fixed to
  `0x93CCAAA0`; all other PIC stub VAs were verified against the
  security-updated Mach-O `__picsymbolstub1` / `__la_symbol_ptr` indirect
  table.  Software Update now launches and draws its buttons/shadows.
- **Clock widget black bars on 9:59 PM -> 10:00 PM width growth**: caused by
  patching `-[NSWindow setOpaque:]` (0x937CE2DC) to force the opaque flag
  clear.  SystemUIServer explicitly calls `[menuBarWindow setOpaque:YES]`;
  ignoring it made the menu bar alpha-capable so status-item rects painted
  transparent BLACK when the clock grew from 3 to 4 hour digits.  Removing
  the `SET_OPAQUE_SITE` patch (keeping `__NSSetWindowOpacity`,
  `-[NSSurface setOpaque:]`, `-[NSSurface _createBackingStore]` and
  `-[NSWindow isOpaque]` forcing non-opaque) keeps menu bar opaque and
  document windows translucent.  Verified with a 9:59 -> 10:00 transition:
  0 black pixels with all patched artifacts installed.
- **Default button pulse / pressed color**: final `PUSH_STATES =
  [0, 3, 2, 1, 3]` in `tools/build_extras_tiger.py` (Puma 4-state -> Tiger
  5-state push buttons) gives a smooth blue pulse on the active default
  button (measured 15 distinct blue shades, `(112,168,225)`..`(175,211,248)`)
  and dark blue normal-pressed buttons (`(85,136,192)` ≈ Puma's
  `(86,138,195)`).  Final Tiger Extras MD5
  `10b729b830f9b5ed6ace620afa843bfe`, final Tiger AppKit MD5
  `10e0a6e709fe3772a2e00e8fb955b5dd`.

## Dock running-app blue square (Jaguar + Tiger)

- Symptom: newly-opened apps showed a faint blue square around the black
  running-app triangle in the Dock on Jaguar and Tiger (not on Puma).
- Cause: Jaguar/Tiger Dock's indicator routine draws a white 0.4 alpha
  `CGContextFillRect` with `CGContextSetCompositeOperation(ctx, 1)` (copy)
  over the triangle's bounding box before filling the black triangle. On
  our translucent Puma background that copy replaces the pinstripe/background
  alpha with white@40%, which composites over the desktop wallpaper as a
  bluish square. The earlier `__literal4` `(0.2549, 0.4118, 0.6667)` zeroing
  was a misdiagnosis and is removed.
- Fix: `tools/patch_dock.py` and `tools/patch_dock_tiger.py` redirect those
  indicator `CGContextFillRect` calls (Jaguar `0x8D1C` and `0xBB4C`; Tiger
  `0x13668` and `0x1D26C`) to a cave `fill_indicator` routine that repaints
  the exact indicator rectangle with the saved Puma background layers
  (patterns + overlays) intersected to that rectangle.  Launch now draws the
  triangle on clean pinstripes with no blue square, and quitting an app
  repaints the old indicator area so the black triangle clears.  A NOP alone
  fixed the square on launch but left the black triangle behind on quit.
  Patched Dock MD5s: Jaguar `36fbcc8121fc31498824c88b7c1a6b97`, Tiger
  `87ed3fdb051da4bd52c224ae50e9b9ec` (`deploylib.py` updated).
  Verified in-place on both VMs (Safari/TextEdit launch and clean quit;
  indicator area returns to surrounding pinstripes).

## Documentation sweep and updated Tiger/Jaguar demo screenshots

- README status rewritten for current Tiger work: removed the stale claim
  that Puma's `LucidaGrande.dfont` is deployed (it is intentionally not
  deployed on Tiger because of ATS compatibility), listed the working
  titlebar/toolbar, AppKit tabs, push-button shadow, Spotlight, Clock,
  Finder/Dock patches, and documented remaining Tiger gaps.
- `docs/THEMING-GUIDE.md` gained an intro pointer and a Tiger section
  covering the Tiger-specific Extras remaps, non-opaque windows/frame
  structure kind 0, toolbar-padding cave, AppKit tab caves, HIToolbox
  menu/shadow caves and Dock/Spotlight/Finder resources; the
  "What is still imperfect?" list now includes the current Tiger/Jaguar
  residuals.  `TODO.md` tracks the unported Carbon `Tabs`/`HITabbedView`
  segmented tabs, Tiger slider/scrollbar geometry, preference icons,
  LucidaGrande compatibility and text-selection colour.
- Added `docs/SCREENSHOT-RECIPE.md` plus reusable helper sources
  `scripts/shotui.m` (compact Cocoa Aqua controls + real `NSTabView` for
  Puma tabs), `scripts/vm-drag.c` (CGPostMouseEvent drag/click),
  `scripts/vm-open-about.c` and `scripts/vm-hide-cursor.c`.
- About This Mac recipe: hold the Apple menu at `(27,11)`, move vertically
  to `(27,34)` first, then horizontally to `(70,34)` and release.  A
  diagonal move crosses the Finder menu title in the menu bar and opens
  “About The Finder…” instead of “About This Mac”.
- Screenshot capture notes: Jaguar uses `~/puma-capture` framebuffer PPM
  (no cursor; `screencapture` on 10.2 emits PDF); Tiger uses UTM screen
  capture after `/tmp/hidecursor` hides the hardware cursor.  SSH
  `screencapture -x` on the Tiger VM hung the SSH session/VM in testing and
  should not be used.
- Replaced `docs/images/puma-on-jaguar.png` and added
  `docs/images/puma-on-tiger.png` (README lists Tiger first, then Jaguar).
  Both show Finder, System Preferences, About This Mac and Cocoa ShotUI
  with Puma raised tabs.  The Carbon `Tabs` control in the old ShotUI was
  still segmented on Tiger; the new screenshot window uses Cocoa
  `NSTabView` while the Carbon port is tracked in `TODO.md`.

## Fix ShotUI push-button clipping and document button types

- Updated `scripts/shotui.m` push buttons from 22 px/11 pt to **24 px/13 pt**
  and recaptured `docs/images/puma-on-tiger.png` and
  `docs/images/puma-on-jaguar.png`.
- Root cause (found with new `scripts/button-test.m`, documented in
  `docs/BUTTON-TYPES.md`): the Puma Aqua rounded push-button bezel is 24 px
  tall; `NSButton` draws it at the bottom of the frame, so a 22 px frame
  clips the top outline/highlight (flat top, curved bottom).  A 24 px frame
  renders the full bezel (26 px centres it with 1 px margins), independent
  of font size; default/disabled buttons clip the same way.  `sizeToFit`
  yields 24 px.  Checkboxes/radios/popup work at 13 pt; the other 10.2
  bezel styles (square/thick/square/shadowless/circular) were also compared
  in `docs/images/button-types-jaguar.png`.  The comparison test showed the
  same results on Tiger and Jaguar.
- Corrected the cursor notes: `~/puma-capture` on Jaguar does include the
  cursor layer (`CGDisplayHideCursor` does not remove it), so
  `scripts/vm-hide-cursor.c` (`/tmp/parkcursor`) now warps the cursor to the
  bottom-right screen corner and hides it; used right before captures on
  both VMs.  `docs/SCREENSHOT-RECIPE.md` was updated accordingly.

