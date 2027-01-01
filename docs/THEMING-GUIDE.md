# How Jaguar was made to look like Puma

This is a behind-the-scenes look at how Mac OS X 10.2 **Jaguar** was themed to
render the Mac OS X 10.1 **Puma** Aqua appearance while keeping Jaguar's
Quartz Extreme-accelerated WindowServer and graphics stack.  It is written to
be readable without a disassembler in front of you, but it includes the
technical details needed to understand and reproduce the patches.

The central rule was simple: **reuse Puma's own pixels, fonts, geometry rules
and compositing constants rather than redrawing Aqua by eye.**  Every visual
decision should come from a Puma resource, binary or rendered reference.

The main text below walks through the Jaguar 10.2 implementation.  Tiger
10.4 follows the same approach with extra remaps and a larger AppKit/
HIToolbox cave; see section 8 for the Tiger-specific summary.

## Why patch Jaguar instead of replacing its UI frameworks?

A tempting shortcut is to copy Puma's `HIToolbox`, `HIServices`,
`CoreGraphics`, `Dock` and other binaries onto Jaguar.  That quickly fails:

- Jaguar's WindowServer and applications expect newer private symbols and
  ABIs.  Puma's `Dock.app`, for example, links against a 10.1-only
  `HIServices.framework` and calls CoreGraphics/CGS entry points that no
  longer exist in 10.2.  Installing the Puma framework made Jaguar's Dock
  crash with obsolete `CGContext`/`CGS` errors.
- Quartz Extreme lives in Jaguar's WindowServer/CoreGraphics/OpenGL stack.
  Swapping in older frameworks would sacrifice acceleration or break it.
- Many apparent differences are tiny policy changes inside otherwise
  compatible Jaguar binaries: one Boolean returned by CoreGraphics, one float
  rounding choice in HIToolbox, a few shadow records in HIServices, or the
  fill calls in Dock's background painter.

So the project keeps Jaguar's architecture, patches only the specific
decisions that changed, and feeds Puma's original artwork or constants into
the Jaguar code paths.  Conceptually there are four kinds of change:

1. **Resource transplants** — move Puma artwork into Jaguar's resource files.
2. **Data/table patches** — restore Puma values in binary tables.
3. **Instruction patches** — flip a branch/return or redirect a call to new
   code compiled for PowerPC.
4. **Compatibility shims** — let a Puma bundle load in Jaguar's host process.

Every modified file is installed atomically and every deployment can be
reverted to byte-identical pristine Jaguar or Tiger files from backups.

## 1. Artwork: merging Puma's `Extras.rsrc`

Most classic Aqua widget artwork lives in HIToolbox's `Extras.rsrc` as
`pxm#` resources: 32-bit pixel maps with multiple states (active, pressed,
disabled, focused, ...).  Puma and Jaguar share 642 `pxm#` IDs, but they are
not identical layouts:

- 630 IDs have the same dimensions and state count, so Puma's pixel data can
  be copied directly.
- 8 IDs have the same geometry but Jaguar added extra states (for example
  `AsyncArrows` or rounded buttons).  Their Puma states are transplanted into
  the matching leading slots and Jaguar-only states are preserved.
- 4 IDs changed geometry between releases (little arrows, popup arrows, small
  popup arrows).  Those are deliberately left as Jaguar so controls do not
  break; their shape is a known remaining polish item.
- 51 IDs exist only in Jaguar (ComboBox, toolbar buttons, drawers, Metal
  window assets, ...) and are kept intact.

`tools/build_extras.py` uses a resource-fork reader/writer (`tools/rsrc.py`)
and `pxm#` codec (`tools/pxm.py`) to do this deterministically, reporting
every copied, transplanted, mismatched and Jaguar-only resource.  The result
is a normal Jaguar-compatible `Extras.rsrc` carrying Puma's Aqua artwork.

This one change accounts for most of the button, checkbox, radio, tab and
progress-bar tone differences.  It also illustrates why "just replace the
whole file" is wrong: Jaguar needs its newer resources and state layouts.

## 2. Text rendering: font, shadows and rasterization

Getting text to match Puma took three independent fixes.

### Font

Puma's `LucidaGrande.dfont` is different from Jaguar's.  The original Puma
font file is installed, and stale font caches are renamed so the system
rebuilds them.

### Text-shadow styles in `HIServices`

Puma's menu-bar, title-bar and push-button text have soft shadows that Jaguar
removed.  In Puma's `HIServices`, a table of 16-byte text-shadow style records
contains the offsets and style strings.  Jaguar zeroed records 1–4.  The patch
restores those records using Jaguar's own native style-descriptor strings, so
`CoreAppearanceGetFontCGStyle` and `CoreAppearanceGetFontShadowOutsets`
return Puma's geometry again and Jaguar draws the shadows itself.

### Why glyphs still looked slightly different

Even with Puma's font installed, direct CoreGraphics text probes differed.
Jaguar's `CGFontShouldQuantize` returned true, selecting a quantized glyph
bitmap path with a coarser subpixel phase grid.  A one-word PowerPC patch
changes that function's return from `li r3,1; blr` to `li r3,0; blr`, keeping
Jaguar's plain 8-bit path.  Single-glyph renders then matched Puma exactly at
fractional x positions and the sizes used by the UI.

## 3. Geometry and drawing rules in `HIToolbox`

Some differences were not artwork at all, but geometry computed in code:

- **Slider thumbs:** Puma's `tinf` metadata stores 19/20 px thumb width
  parameters, but Jaguar's `GetTrackLayoutID` hardcodes a 21 px minimum for
  plain sliders, shortening the travel.  Redirecting that path lets Jaguar use
  the orientation/theme parameters Puma used.
- **Scrollbar thumb width:** Jaguar called `ceilf` in `GetThumbWidth`, making
  proportional thumbs one pixel too wide.  A tiny PowerPC trampoline computes
  `-ceilf(-f)` (floor), matching Puma.
- **Vertical scrollbar thumb frame/phase:** Jaguar's `LayoutEngine` switched
  from Puma's bottom-up CoreGraphics coordinates to top-left coordinates and
  only flips parts locally at draw time.  Two leftover expressions in
  `CalculateSubIDCG` still used the old bottom-up assumptions, selecting
  different cap frames and fill rows.  The patch rewrites those expressions:
  the frame index becomes `(part.y - bounds.y) mod 16`, and the phase becomes
  `bounds.y - part.y`.
- **Patterned fill anchoring:** when a fill tile is anchored inside a taller
  part rectangle, Puma placed it at `rect.y + (rect.h - imageH)` for active
  patterned fills.  A small injected code cave in `DrawPartCG` restores that
  offset only when the state-data flags indicate that case.

After these fixes, the entire inactive window and all static controls
(buttons, checkboxes, radios, popup, fields, tabs, group box, disclosure
triangle, separator, sliders and both scrollbars) matched Puma with **zero
differing pixels** in the controlled TestUI window.  Remaining differences
are animated controls (testing phase) and the known menu/title/tone items.

## 4. Making Puma's `Clock.menu` load in Jaguar

Puma's menu-bar clock had a soft shadow because Puma's `Clock.menu` bundle
contains its own executable view class with a shadow style.  Jaguar's clock
bundle has no executable; `SystemUIServer` implements the clock itself and
only instantiates menu extras whose principal class is on a hardcoded
whitelist.

Puma's clock therefore could not just be copied in with its original class
names, because Jaguar's already-loaded classes would win (or the extra would
be ignored).  The fix renames Puma's classes inside its binary to unused names
of equal or shorter length:

- `MBCView` → `PBCView`
- `AppleClockExtra` → `WorkspaceMenu`

`WorkspaceMenu` happens to be on Jaguar's whitelist but unused in this setup.
Setting Puma's `Info.plist` `NSPrincipalClass` to `WorkspaceMenu` makes
`SystemUIServer` load the Puma bundle through its normal `NSBundle` path.  The
actual drawing, resources and shadow code remain Puma's, and Jaguar's
CoreGraphics accepts Puma's shadow dictionary keys.

This is a neat example of a compatibility shim: no Jaguar UI binary needed to
be patched, only Puma's bundle was renamed just enough to pass through
Jaguar's class whitelist.

## 5. Preference-pane icons and caches

Comparing every preference-pane TIFF showed that most were already identical
between 10.1 and 10.2.  Only four changed: Desktop, Keyboard, Mouse and
Universal Access.  Those four Puma TIFFs are installed, and System
Preferences' `com.apple.preferencepanes.cache` is renamed to `.jagorig` so it
rebuilds with the Puma icons.  Reverting restores both the original TIFFs and
the original cache.

## 6. The Dock: injecting a Puma background painter into Jaguar's Dock

The Dock was the most interesting binary-patching problem.  Puma's Dock drew a
translucent, pinstriped background; Jaguar replaced it with a nearly flat
fill.  Puma's `left.pdf`, `middle.pdf` and `right.pdf` are actually tiny 8×8
RGB pattern tiles rendered as PDFs.  Puma's Dock creates CGPatterns from them,
fills the base with `middle` at `0.55` alpha, adds narrow `left`/`right` edge
pattern strips, then paints two solid edge overlays (grey `0.9176` at `0.55`
and white `0.975` at `0.8`) using Copy compositing.  Jaguar's Dock still has
all the CoreGraphics and CGPattern helper code needed to do the same, but its
`-drawRect:`-like background routine calls plain fills instead.

Instead of trying to run Puma's Dock (which crashes due to its missing private
framework and obsolete CGS APIs), `tools/patch_dock.py` modifies a pristine
Jaguar `Dock.app`:

1. **Recover the exact Puma tiles.**  The three PDFs are rasterized with macOS
   `sips` to 8×8 PNGs, verifying the MD5 of each Puma PDF first.  Their RGB
   pixels and relative row phase are preserved; the alpha byte is set to 140
   (`round(0.55 × 255)`) matching Puma's pattern alpha.  A one-row phase
   rotation aligns the pattern with Jaguar Dock's window origin, and the left
   and right strips map the shaded edge columns into the two-pixel strip
   positions that Puma used.  The resulting `left.png`, `middle.png` and
   `right.png` are added to `Dock.app/Contents/Resources`.

2. **Add a new Mach-O segment for code and strings.**  The patched binary
   gets a new `__PUMA` segment at virtual address `0x40000` (file offset
   `0x37000`, one page, rwx) by appending a `LC_SEGMENT` load command in the
   header's spare padding and extending the file.  That page holds compiled
   PowerPC code plus the three absolute resource paths.

3. **Write the replacement painter.**  `tools/dock_cave.c` is compiled on
   Puma's GCC 2.95.2 with `cc -O2 -fno-pic -c`.  It contains no imports or
   relocations; every external call is a hardcoded absolute entry point inside
   this exact Jaguar Dock binary (CoreGraphics/CoreFoundation stubs and Dock's
   own `MakeImagePattern` helper).  The compiled `.text` is embedded in
   `patch_dock.py` with a SHA-256 check.  At runtime it lazily creates the
   three CGPatterns from the PNGs (cached at `0x40f00`), fills the base with
   the middle pattern, paints the left/right strips, and draws Puma's grey and
   white edge overlays with the same colors and alphas Puma used.

4. **Redirect three call sites.**  In Jaguar Dock:
   - the main background fill call is changed to a PowerPC `bl` targeting
     `fill_middle`;
   - the old inner-edge overlay fill call is replaced with a `nop`, because
     `fill_middle` now paints that geometry with Puma's constants;
   - the outer highlight fill call branches to `fill_overlay2`, which uses
     Puma's white `0.975` / alpha `0.8` values.

   Each original instruction word is checked before patching.

A few practical lessons from this work:

- **PowerPC float code can drag in helper calls.**  At `-O2`, arithmetic on
  nonvolatile floating-point registers made GCC emit calls to `saveFP`/`restFP`,
  which do not exist at fixed addresses in Dock.  Splitting the float add/sub
  into tiny noinline helpers (`fadd_bits`/`fsub_bits`) kept the object free of
  undefined symbols; the build verifies the object's symbol table and `.text`
  size/hash before embedding it.
- **Pattern phase matters.**  Rotating the tile rows by one and aligning the
  edge strip columns made the stripe phase match Puma relative to the window
  border.
- **Keep Jaguar's Dock features.**  Only the background painter was replaced;
  Dock's icons, magnification, menus, process management and Quartz Extreme
  compositing remain Jaguar's.

The patched Dock runs stably on Jaguar and shows Puma's pinstripes and bright
border.  Jaguar's Dock window geometry still differs by about one pixel in
place (border at screen row 1125 vs Puma's 1126, and slightly different
width), which is tracked as a remaining visual polish item rather than a
reason to replace the Dock.

## 7. Making it reproducible and reversible

All of the above is automated from the host in `scripts/`:

- `scripts/deploylib.py` defines every target's pristine and final MD5,
  includes full file manifests for the `Clock.menu` and `Dock.app` bundles,
  fetches pristine originals from guest backups (verifying they are pristine
  rather than trusting the live system), handles SSH retries, uploads one tar
  stage, verifies remote MD5s, and checks the final state after reboot.
- `scripts/deploy.py` rebuilds every artifact from those originals using the
  tools in `tools/`: `Extras.rsrc`, `HIServices`, `CoreGraphics`, `HIToolbox`,
  Puma font, preference icons, `Clock.menu` and the patched `Dock.app`.
- Installation is atomic.  Ordinary files are copied to a temp file in the
  same directory, chowned/chmodded, and renamed over the target.  Multiple-file
  bundles (`Clock.menu`, `Dock.app`) are copied to a sibling temp directory and
  swapped into place with a rename, then the old directory is removed.  This
  avoids the stale-mapped-page problem seen with in-place overwrites.
- The first deploy creates `/var/backups/*.jaguar-orig` files and tar backups
  for the two bundles; later deploys verify those backups against known
  pristine MD5s before touching anything.
- `scripts/revert.py` verifies backup contents, restores every file and bundle
  atomically, restores original font/preference cache names, reboots and
  verifies pristine MD5s.  `reboot_and_wait` waits for the guest to actually
  shut down and come back up (`shutdown -r +1` is launched in the background
  and SSH-down is confirmed before waiting for SSH-up) so verification never
  runs before the reboot.

The full deploy → revert → deploy cycle with reboots has been tested on
Jaguar and Tiger (including the security-updated Tiger builds), along with
`--no-reboot` modes.  Local VM details and Puma asset paths live in an
untracked `scripts/vm.local`; nothing secret is committed.

## 8. Tiger 10.4: the same approach with new obstacles

Tiger shares most Puma control artwork with Jaguar, but moved several
mechanisms:

- **Tiger-specific Extras remaps:** live windows use new titlebar/button
  slots; `build_extras_tiger.py` copies Puma titlebar/endcap art, remaps
  live large/small/smallest window buttons, rebuilds the 16x22 root-menu
  caps from Puma corners/fill, sets the selected menu pill and copies Puma
  pattern brushes (About/dialog pinstripes).
- **Translucency and frame structure:** Tiger windows are forced
  alpha-capable (`NSSurface`/`NSWindow` patches) and HIToolbox's
  `HIWindowFrameView::RecalculateStructureKind` is forced to structure kind
  0 so Finder/Carbon toolbar windows use the shared Puma titlebar art and a
  pinstriped toolbar instead of opaque Metal.  A header cave adds 2px to
  `HIToolbarView::LayoutChildrenSelf`'s row-start y to centre Finder's
  toolbar buttons between the titlebar divider and the content edge.
- **AppKit NSTabView:** Tiger switched tabs to segmented pills (kind 138).
  `patch_appkit_tiger.py` redirects `_drawThemeTab:withState:inRect:` to a
  PPC cave that draws Puma's kind-106/107 half caps and 8px tiled fills
  via `NSImage drawInRect:fromRect:` (`drawslice`/`tileslice`), draws the
  kind-109 pane border and kind-108 tab bar, moves label rects up 2px,
  fetches inactive variation 7 / fill part 3 when the window is not key,
  draws pressed tabs (state 2) with kind-107 theme part 2, expands
  `_tabRectForTabViewItem:`'s rect height by 2px for
  `_setNeedsDisplayForTabViewItem:` so switching repaints the full 27px
  selected-tab art, and redirects `-_windowChangedKeyState` to redraw the
  whole tab view on key changes.  The cave lives in the 3140-byte header
  padding.
- **HIToolbox:** menu-title background tile gating, scoped
  `CGContextSetShadow` for Puma menu-title/Carbon push-button shadows, and
  the frame/toolbar caves; menus retain Puma's blue highlight and white
  selected text.
- **Other resources:** Puma Clock.menu runs through a class-name
  compatibility shim; Spotlight status/popup TIFFs are replaced with Puma
  pinstriped versions; Finder/CoreTypes icons and Dock `finder.png` are
  replaced; Tiger's Dock uses the same Puma pattern cave as Jaguar but with
  Tiger's own Dock stubs and a new `__PUMA` segment.
- **Not ported yet:** Carbon `Tabs` (`HITabbedView`) is still segmented on
  Tiger (the AppKit tab cave is Cocoa-only), HIToolbox slider/scrollbar
  geometry/track phases, preference-pane icons, and the CoreGraphics
  text-rendering toggle.  Puma's 10.1 LucidaGrande is intentionally not
  deployed on Tiger (ATS compatibility).

## What is still imperfect?

The project documentation is deliberately explicit about remaining gaps:

- Animated controls (pulsing default button, indeterminate/determinate
  progress bars) differ by animation frame phase, not yet proven identical.
- Window title and menu-bar text have subpixel/1 px placement differences,
  and title-bar/menu-bar background tone has small ±1–2 differences tied to
  `clut`/`clr#`/`plut`/`tmet`/`tinf` structural differences not yet merged.
- Four small arrow `pxm#` resources changed geometry between Puma and Jaguar
  and remain Jaguar-shaped for now.
- The Dock window itself is positioned/sized about a pixel differently from
  Puma, and menu-bar bottom-edge blending still differs.
- Tiger still has stock blue text-selection colour vs Puma's grey, slightly
  heavier small-text antialiasing, minor pane-border shadow rounding and
  clock-spacing differences; Carbon tabs and Tiger slider/scrollbar geometry
  remain listed in `TODO.md`.  The Tiger/Jaguar demo screenshots are
  documented in [`SCREENSHOT-RECIPE.md`](SCREENSHOT-RECIPE.md).

The engineering history, including failed experiments and exact offsets/MD5s,
is in [`PORTING-LOG.md`](PORTING-LOG.md).
