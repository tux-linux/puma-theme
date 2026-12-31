# Demo screenshot recipe (Tiger and Jaguar VMs)

The README screenshots are composed on the 1920×1200 Tiger and Jaguar VMs
with the Puma theme deployed and rebooted.  They show Finder, System
Preferences, About This Mac, and a compact **Cocoa** Aqua-controls window
(`scripts/shotui.m`) that includes a real `NSTabView` so the Puma-style
raised tabs are visible (the Carbon Tabs control is not ported on Tiger
yet — see `TODO.md`).

Helper sources committed for this:

- `scripts/shotui.m` — compact Cocoa controls + `NSTabView` window
  (compile-time `SHOTUI_TITLE`; layout 640×326 content, window at
  `(640, 720)` on 1920×1200).
- `scripts/vm-drag.c` — CGPostMouseEvent drag/click helper (`/tmp/drag x1 y1 x2 y2 [steps]`).
- `scripts/vm-open-about.c` — opens Apple menu → **About This Mac**
  (`/tmp/menupath`) without accidentally opening “About The Finder…”.
- `scripts/vm-hide-cursor.c` — parks the hardware cursor in the
  bottom-right screen corner and hides it (`/tmp/parkcursor`).  Needed on
  both VMs: UTM capture on Tiger omits the pointer once hidden, while
  Jaguar's direct-framebuffer `~/puma-capture` still reads the cursor
  layer, so warping it out of the composition is what keeps Jaguar clean.
- `scripts/button-test.m` — button/control type comparison used to check
  push-button sizing; findings are in [`BUTTON-TYPES.md`](BUTTON-TYPES.md).

Copy files to the VM with `ssh user@host 'cat > /tmp/...' < file` (old
`scp` is unreliable on these guests; `scripts/deploylib.py` has an
`SSHClient` if you prefer password automation).

## 1. Build the screenshot helpers on each VM

Substitute `Tiger` or `Jaguar` for the title:

```sh
cc -o /tmp/drag /tmp/vm-drag.c -framework ApplicationServices
cc -o /tmp/menupath /tmp/vm-open-about.c -framework ApplicationServices
cc -o /tmp/parkcursor /tmp/vm-hide-cursor.c -framework ApplicationServices

rm -rf /tmp/ShotUI.app
mkdir -p /tmp/ShotUI.app/Contents/MacOS
cc -DSHOTUI_TITLE='"Puma on Tiger - Aqua Controls"' \
   -o /tmp/ShotUI.app/Contents/MacOS/ShotUI \
   /tmp/shotui.m -framework AppKit -framework Foundation
```

(or `Puma on Jaguar - Aqua Controls` on Jaguar).  `scripts/shotui.m` uses
`float` instead of `CGFloat` so the Jaguar 10.2 headers compile it as-is.

Create `/tmp/ShotUI.app/Contents/Info.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple Computer//DTD PLIST 1.0//EN"
 "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleExecutable</key><string>ShotUI</string>
  <key>CFBundleIdentifier</key><string>local.puma.shotui</string>
  <key>CFBundleName</key><string>Aqua Controls</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>NSPrincipalClass</key><string>NSApplication</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleVersion</key><string>1.0</string>
</dict>
</plist>
```

## 2. Arrange Finder on the left

Jaguar (Computer view with Macintosh HD + Network):

```sh
osascript -e 'tell application "Finder" to close every window'
osascript -e 'tell application "Finder" to open home'
osascript -e 'tell application "Finder" to set bounds of window 1 to {90, 195, 720, 640}'
osascript -e 'tell application "Finder" to activate'
sleep 1
# Computer toolbar icon is at (273,214) for this exact window bounds.
# First click activates if needed; second click presses the icon.
/tmp/drag 273 214 273 214 2
sleep 1
/tmp/drag 273 214 273 214 2
```

Tiger (Applications folder with sidebar):

```sh
osascript -e 'tell application "Finder" to close every window'
osascript -e 'tell application "Finder" to open (POSIX file "/Applications")'
osascript -e 'tell application "Finder" to set bounds of window 1 to {90, 195, 720, 640}'
osascript -e 'tell application "Finder" to activate'
```

## 3. Open About This Mac (both OSes)

```sh
osascript -e 'tell application "Finder" to activate'
sleep 1
/tmp/menupath
sleep 2
```

**Important (**why a diagonal drag is wrong): `vm-open-about` holds the
mouse down at the Apple menu `(27,11)`, moves **vertically first** to
`(27,34)` (still inside the Apple menu), then horizontally to `(70,34)`
and releases over the first item `About This Mac`.  A straight diagonal
drag crosses the `Finder` menu title while still in the menu bar, so menu
tracking switches to the Finder menu and opens **“About The Finder…”**
instead.  The About This Mac window opens centred around x≈810, y≈200 on
the 1920×1200 screen.

## 4. Open System Preferences on the right

```sh
open "/Applications/System Preferences.app"
```

Wait for the window — first launch on Tiger can take ~20–30 s (the panes
are loading; don't assume it failed).  System Preferences remembers its
last position, so verify with a quick UTM screen capture if needed and drag
its titlebar with `/tmp/drag` to the upper-right area (top ~90–100, left
~1190–1200) so it sits above the ShotUI window (top 720):

- Jaguar fresh centre `(660, ~104)`: drag `(800,115)` → `(1340,113)`.
- Tiger fresh centre `(670, ~158)`: drag `(750,169)` → `(1270,99)`.

(or simply drag from the visible empty titlebar to the target upper-right
position; keep the window bottom above y≈700 so ShotUI does not overlap).

## 5. Launch the Cocoa Aqua Controls window (ShotUI)

```sh
open /tmp/ShotUI.app
sleep 2
```

ShotUI brings itself to the front; the menu bar should show
`Aqua Controls`.  Its `NSTabView` shows the Puma raised tabs (`One`,
`Two`, `Three`) on both Jaguar and Tiger.

Push buttons in ShotUI use **24 px-high frames with the 13 pt system
font**.  A 22 px frame clips the top of the Puma Aqua rounded bezel (flat
top, curved bottom); see [`BUTTON-TYPES.md`](BUTTON-TYPES.md) and
`scripts/button-test.m` for the comparison test and pixel evidence.

## 6. Capture

### Tiger

Tiger's UTM capture is reliable; do **not** use SSH `screencapture` on the
Tiger VM — in testing it blocked the SSH session/VM.  Park/hide the cursor
first (after all window drags are done) so UTM does not capture the
pointer:

```sh
# on the Tiger guest:
/tmp/parkcursor
sleep 1
```

```sh
# on the host:
osascript -e 'tell application "UTM"' \
  -e 'set vm to virtual machine "Tiger"' \
  -e 'capture screen vm to (POSIX file "/tmp/puma-on-tiger.png")' \
  -e 'end tell'
```

### Jaguar

Jaguar's `screencapture` emits PDF, so use the existing framebuffer helper
`~/puma-capture`, which writes `/tmp/puma-screen.ppm`:

```sh
# on the Jaguar guest:
/tmp/parkcursor      # park cursor: puma-capture still reads the cursor layer
sleep 1
~/puma-capture
```

Fetch `/tmp/puma-screen.ppm` via SSH (`cat /tmp/puma-screen.ppm`) and
convert to PNG on the host, e.g. with PIL:

```python
from PIL import Image
Image.open('/tmp/jag-fixed.ppm').save('docs/images/puma-on-jaguar.png')
```

Save the results as `docs/images/puma-on-tiger.png` and
`docs/images/puma-on-jaguar.png`; README lists **Tiger first**, then
Jaguar.

## Gotchas seen during capture

- On Jaguar 10.2 `NSScroller` must be enabled and stored with
  `setFloatValue:knobProportion:` (fractions 0..1), then
  `setNeedsDisplay:YES`; otherwise only the empty trough draws.
- `NSButton` in 10.2 does not implement `setControlSize:`; the Cocoa
  ShotUI uses standard-height buttons.  Rounded push buttons must be at
  least **24 px** tall (use 24 px + 13 pt), or the top bezel clips — flat
  top, curved bottom.  See [`BUTTON-TYPES.md`](BUTTON-TYPES.md).
- Never leave an alert dialog open at capture time: quit/reopen ShotUI or
  dismiss it with `/tmp/drag` at the alert button.
- `System Preferences` and `About This Mac` stay in the background; only
  ShotUI should be the key window so its default button is blue and the
  other window titlebars are inactive/grey.
