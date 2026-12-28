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
