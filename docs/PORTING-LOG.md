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
