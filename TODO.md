# TODO

- [x] **Jaguar Finder / Back-Forward arrows:** fixed by
  `tools/build_finder_jaguar.py` and deployed as Finder `Localized.rsrc`
  (Puma Back arrow PICTs 7600, 7601, 7602, 7605-7609),
  `toolbar.plist` (Puma default items only; no Forward/Search), and
  `SystemIcons.bundle/.../iMac.icns` (Puma black-monitor `computer.icns`).
  Verified visually on the Jaguar VM.

- [x] **Jaguar Mail setup dialog button shadows:** root cause was AppKit,
  not HIServices font records: Puma's `-[NSButtonCell _setTextShadow]` and
  its two calls from `drawInteriorWithFrame:inView:` were removed in Jaguar,
  so Cocoa push buttons (including Mail's setup dialog and AquaTerm's
  preferences) lost their text shadow.  `tools/patch_appkit_jaguar.py`
  restores the Puma Ka=0.6 shadow style for all `NSButtonCell` title draws.
  Verified against Puma's Mail dialog and AquaTerm preferences on Jaguar.

- [x] **Tiger menu bar chrome and shadows:** `tools/build_extras_tiger.py`
  now builds Tiger's 16x22 `pxm#2028` Root Menu Caps from Puma's 6 px corners
  plus 2 px of Puma Root Menu Fill on each side (pixel-identical to Puma's
  rounded corner).  `tools/patch_hitoolbox_tiger.py` skips the per-title
  background tile that caused vertical lines between labels and wraps
  `HIMenuBarView::DrawTextTitle`'s `HIThemeDrawTextBox` call with a scoped
  `CGContextSetShadow` so every title, including the bold application name,
  gets Puma's soft gray shadow.  Tiger `HIServices` stays pristine.

- [x] **Tiger menu-bar clock:** Puma's `Clock.menu` runs on Tiger using
  `tools/patch_clock_bundle.py` (deployed as `CLOCK_BUNDLE_TIGER`), matching
  Puma's date/clock text and shadow.

- [ ] **Tiger Carbon `Tabs` control (HITabbedView):** the AppKit
  `NSTabView` tab patch only affects Cocoa; Carbon `CreateTabsControl` /
  `HITabbedView` still uses Tiger's segmented `SegTab` artwork on Tiger.
  Port Puma's raised foreground/secondary tab drawing to HIToolbox (or map
  `HITabbedView` to the Puma tab path) so Carbon apps and `TestUI` show
  Puma tabs too.  The demo screenshots temporarily use the Cocoa
  `scripts/shotui.m` window with a real `NSTabView` for Puma tabs.

- [ ] **Tiger HIToolbox slider/scrollbar geometry and track phases:** still
  Jaguar-only (`patch_hitoolbox_layout.py` / `patch_hitoolbox_track.py`);
  Tiger's own scrollbar/slider metrics are not yet ported.

- [ ] **Tiger preference-pane icons and LucidaGrande:** preference-pane
  icons are still Jaguar-only; Puma's 10.1 `LucidaGrande.dfont` is not
  deployed on Tiger due ATS compatibility issues (see README).

- [ ] **Tiger text selection colour:** stock Tiger
  `selectedTextBackgroundColor`/`selectedControlColor` is blue
  (181,213,255) vs Puma's grey (194,194,194); investigate theme/AppKit
  colour source if full Puma parity is wanted.
