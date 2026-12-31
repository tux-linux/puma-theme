# Button/control type comparison (`scripts/button-test.m`)

While composing the Tiger/Jaguar demo screenshots the push buttons in the
Cocoa ShotUI window looked wrong: their tops were **flat and clipped**
while the bottoms stayed rounded.  A small comparison window was built to
isolate the cause and document which AppKit button configurations render
the themed Puma Aqua artwork correctly.

![Button type comparison on Jaguar](images/button-types-jaguar.png)

## Running the comparison

The source is `scripts/button-test.m`.  It builds against the 10.2/10.4
headers (`float` instead of `CGFloat`) and works on both VMs:

```sh
cc -o /tmp/ButtonTest.app/Contents/MacOS/ButtonTest \
   /tmp/button-test.m -framework AppKit -framework Foundation
# Info.plist: CFBundleExecutable = ButtonTest,
#             NSPrincipalClass = NSApplication,
#             CFBundlePackageType = APPL
open /tmp/ButtonTest.app
```

It shows a grid of `NSButton`/control variants:

- rounded push buttons with frame heights **22, 24 and 26 px**, at font
  sizes **11 and 13 pt**, plus a `sizeToFit` button;
- default (Return key equivalent) and disabled rounded push buttons at
  the same heights;
- checkboxes, radio buttons and a popup;
- the other bezel styles that exist in the Jaguar 10.2 `NSBezelStyle`
  enum: regular square, thick square, thicker square, shadowless square
  and circular.

The screenshot above was captured with the same helper tools used for the
demo screenshots (`parkcursor` + `~/puma-capture`); the same window was
also run on the Tiger VM and showed identical clipping/correct cases.

## Findings

### Rounded push buttons need a 24 px frame

The Puma Aqua rounded bezel artwork is **24 px tall**.  `NSButton` with
`NSRoundedBezelStyle` draws that fixed-height bezel at the bottom of its
frame.  A **22 px** frame clips the top two rows — the dark outer outline
and the upper highlight — leaving the flat top/rounded bottom seen in the
first screenshots.  At **24 px** the full bezel is drawn; at **26 px** the
same 24 px bezel is centred with a 1 px margin above and below.

Pixel profiles down the centre of a button show the difference:

| Frame height | Top rows (red channel) | Bottom rows | Result |
|---|---|---|---|
| 22 px | `180, 210, 219, 225, 228` | `125, 146, 178` | top outline (`124`/`180` dark row) missing → flat top |
| 24 px | `124, 180, 210, 219, 225` | `122, 151, 190, 202` | complete rounded bezel |
| 26 px | `124, 180, 210, ...` | complete | 24 px bezel centred with 1 px margin |

Font size is **not** what clips the bezel: a 24 px button works at 11 pt
and 13 pt.  The “f13” cases looked right in the first comparison because
they happened to be the ones using 24/26 px frames.  Use **24 px height**
and the standard Aqua **13 pt system font** for push buttons; `sizeToFit`
also produces a 24 px-tall button.

The same rule applies to **default** (blue highlight) and **disabled**
rounded push buttons: 22 px clips the top bezel, 24 px is correct.

### Other controls

- Checkboxes, radio buttons and the popup render correctly at 13 pt.
- The other 10.2 bezel styles (`RegularSquare`, `ThickSquare`,
  `ThickerSquare`, `ShadowlessSquare`, `Circular`) draw their own
  artwork and were not used in ShotUI; newer styles such as disclosure/
  help/round-rect are not in the Jaguar 10.2 headers.
- `scripts/shotui.m` was updated to use 24 px push buttons at 13 pt; the
  Tiger and Jaguar demo screenshots were recaptured with the fixed window.
