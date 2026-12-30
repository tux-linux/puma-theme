#!/usr/bin/env python3
"""Build a Tiger (10.4) Extras.rsrc with Puma (10.1) artwork.

Tiger's live UI uses a different set of pxm# slots than Jaguar for window
chrome and controls (for example live large window buttons are 4690/4700/4710
and titlebars gained extra states).  This builder merges Puma artwork into
Tiger's Extras.rsrc using the Tiger-specific remaps validated in the earlier
Tiger 10.4 Puma theme investigation:

  * window titlebar/endcap states copy Puma's original pxm# art and
    alpha (premultiplied inactive art composites over the desktop on
    both Puma and Tiger once AppKit windows are non-opaque);
  * Tiger live large/small/smallest window buttons remapped from Puma's
    legacy button resources with the appropriate crop/state maps;
  * matching control artwork (checkboxes, radios, buttons, sliders, tabs,
    menus, progress bars, backgrounds, ...) copied when geometry and state
    count match, with Aqua push buttons remapped from 4 to 5 states.

Every non-pxm# resource is verified unchanged.

Usage:
  python3 tools/build_extras_tiger.py --puma PUMA/Extras.rsrc \
      --tiger TIGER/Extras.rsrc --out Extras.rsrc [--report report.txt]
"""
from __future__ import annotations

import argparse
import os
import re
import struct
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import pxm  # noqa: E402
from rsrc import Rsrc  # noqa: E402

PXM = b"pxm#"
TIGER_EXTRAS_MD5 = "4add805b0aafccfb0585b3c0019175ae"
PUMA_EXTRAS_MD5 = "c8c7af59769b52fd976a246a87e26fe1"

TITLEBARS = (2004, 2005, 2267, 2268, 2210, 2216, 2217, 2208)
DIRECT = (2202, 2203, 2025, 2026, 2027, 2375, 2770, 2780)

LARGE_BUTTONS = {
    4690: 200, 4700: 210, 4710: 220,
    13176: 10182, 13178: 10183, 13180: 10184,
    13177: 10161, 13179: 10171, 13181: 10181,
}
BUTTON_EXTRA = {
    (12, 9): [8, 5, 8],
    (7, 6): [5],
}
BUTTON_CROP = (2, 1, 17, 17)

SMALL_BUTTONS = {
    201: 201, 211: 211, 221: 221,
    10191: 201, 10201: 211, 10211: 221,
    10212: 201, 10213: 211, 10214: 221,
}
SMALLEST_BUTTONS = {
    2204: 2204, 2205: 2205, 2206: 2206,
    10361: 10361, 10381: 10381,
    13071: 13071, 13072: 13072, 13073: 13073, 13074: 13074,
}
EXTRA_LAST = [4]

CONTROL_RE = re.compile(
    r"checkbox|radio|push button|popup button|slider|tab|progress|menu|"
    r"list|arrow button|bevel|stepper|grabber|dial|text field|edit text|"
    r"frame|scroll|placard|background",
    re.I,
)
# Puma's 4-state Aqua push buttons: 0=normal gray, 1=light blue (normal
# pressed / default pulse light), 2=disabled, 3=dark blue (default pressed /
# default pulse dark).  Tiger's 5-state slots used by AppKit are 0=normal,
# 1=light pressed (normal buttons and default pulse light), 2=disabled,
# 3=dark pressed/default pulse dark, 4=unused duplicate dark.  Keep both
# pressed states in their own slots; the accompanying AppKit patch stops the
# default-pressed path from overpainting the dark part 1 with the light
# part 2, so Cancel-held stays light and Save-held stays dark like Puma.
PUSH_STATES = [0, 1, 2, 3, 3]


def md5_bytes(data: bytes) -> str:
    import hashlib

    return hashlib.md5(data).hexdigest()


def verify_untouched(before: Rsrc, after: Rsrc, changed) -> list:
    changed_set = set(changed)
    bad = []
    for rtype in before.types:
        if rtype == PXM:
            continue
        for ref in before.refs[rtype]:
            if (rtype, ref.id) in changed_set:
                continue
            other = after.find(rtype, ref.id)
            if other is None or other.data != ref.data:
                bad.append((rtype, ref.id))
    return bad




def transplant_titlebar(base_data, source_data, rid):
    """Transplant Puma's titlebar/endcap pixels for every Tiger state.

    Tiger gains a third titlebar state; Puma has active (0) and
    inactive (1) art.  State 0 maps to Puma's active art; inactive
    states map to Puma's inactive art.  Util pieces (2216/2217/2210/
    2208) are opaque stripe art with a single Puma state and reuse it.
    Masks come from the Puma source.
    """
    hb, hs = pxm.header(base_data), pxm.header(source_data)
    src_images, src_masks = pxm.decode(source_data)
    _, base_masks = pxm.decode(base_data)
    pick = []
    for k in range(hb["count"]):
        if hs["count"] >= 2:
            pick.append(0 if k == 0 else 1)
        else:
            pick.append(0)
    imgs = [src_images[i] for i in pick]
    masks = [src_masks[min(i, len(src_masks) - 1)] for i in pick]
    masks = masks[:len(base_masks)]
    while len(masks) < len(base_masks):
        masks.append(masks[-1])
    return pxm.encode(base_data, imgs, masks)


def build(puma_path: str, tiger_path: str, out_path: str) -> str:
    source = Rsrc.load(puma_path)
    base = Rsrc.load(tiger_path)
    stock = Rsrc.load(tiger_path)

    got_puma = md5_bytes(open(puma_path, "rb").read())
    got_tiger = md5_bytes(open(tiger_path, "rb").read())
    if got_puma != PUMA_EXTRAS_MD5:
        raise SystemExit(
            f"Unexpected Puma Extras.rsrc MD5 {got_puma} (expected {PUMA_EXTRAS_MD5})"
        )
    if got_tiger != TIGER_EXTRAS_MD5:
        raise SystemExit(
            f"Unexpected Tiger Extras.rsrc MD5 {got_tiger} (expected {TIGER_EXTRAS_MD5})"
        )

    changed: list[tuple[bytes, int]] = []
    notes: list[str] = []

    for rid in TITLEBARS:
        data = transplant_titlebar(
            base.get_data(PXM, rid), source.get_data(PXM, rid), rid
        )
        base.set_data(PXM, rid, data)
        changed.append((PXM, rid))
    notes.append(f"titlebars transplanted/copied: {len(TITLEBARS)}")

    for rid in DIRECT:
        base.set_data(PXM, rid, source.get_data(PXM, rid))
        changed.append((PXM, rid))

    for rid, src_id in LARGE_BUTTONS.items():
        base_data = base.get_data(PXM, rid)
        source_data = source.get_data(PXM, src_id)
        key = (
            pxm.header(base_data)["count"],
            pxm.header(source_data)["count"],
        )
        data = pxm.remap_button(
            base_data,
            source_data,
            crop=BUTTON_CROP,
            extra_states=BUTTON_EXTRA[key],
        )
        base.set_data(PXM, rid, data)
        changed.append((PXM, rid))
    notes.append(f"live large window buttons remapped: {len(LARGE_BUTTONS)}")

    for mapping in (SMALL_BUTTONS, SMALLEST_BUTTONS):
        for rid, src_id in mapping.items():
            base_data = base.get_data(PXM, rid)
            source_data = source.get_data(PXM, src_id)
            data = pxm.remap_button(
                base_data, source_data, extra_states=EXTRA_LAST
            )
            base.set_data(PXM, rid, data)
            changed.append((PXM, rid))
    notes.append(
        "small/smallest window buttons remapped: "
        f"{len(SMALL_BUTTONS) + len(SMALLEST_BUTTONS)}"
    )

    customised = {rid for rtype, rid in changed if rtype == PXM}
    controls = 0
    for ref in source.refs.get(PXM, []):
        rid = ref.id
        if rid in customised:
            continue
        target = base.find(PXM, rid)
        if target is None:
            continue
        name_src = source.name_of(ref)
        name_dst = base.name_of(target)
        if name_src != name_dst:
            continue
        hs = pxm.header(ref.data)
        hb = pxm.header(target.data)
        same_shape = (hb["w"], hb["h"], hb["count"]) == (
            hs["w"], hs["h"], hs["count"]
        )
        if same_shape and CONTROL_RE.search(name_src):
            data = ref.data
        elif (
            name_src.lower().startswith("push button")
            and (hs["w"], hs["h"]) == (hb["w"], hb["h"])
            and hs["count"] == 4
            and hb["count"] == 5
        ):
            images, masks = pxm.decode(ref.data)
            _, base_masks = pxm.decode(target.data)
            # Reorder Puma's 4 states into Tiger's 5-state slot layout.
            chosen_masks = [
                masks[min(k, len(masks) - 1)] for k in PUSH_STATES
            ][:len(base_masks)]
            while len(chosen_masks) < len(base_masks):
                chosen_masks.append(chosen_masks[-1])
            data = pxm.encode(
                target.data, [images[k] for k in PUSH_STATES], chosen_masks
            )
        else:
            continue
        base.set_data(PXM, rid, data)
        changed.append((PXM, rid))
        controls += 1
    notes.append(f"control resources merged: {controls}")

    # Tiger's root menu caps are 16x22 and HIToolbox uses the outer 8 px on
    # each side.  Puma's caps are 12x22 with 6 px corners, so build a 16x22
    # symmetric caps image from Puma's 6 px corners and 2 px of Puma's menu
    # fill on each side.  This removes Tiger's glossy top-left corner while
    # keeping the exact Puma corner pixels.
    puma_caps, _ = pxm.decode(source.get_data(PXM, 2028))
    puma_fill, _ = pxm.decode(source.get_data(PXM, 2029))
    cap, fill = puma_caps[0], puma_fill[0]
    root_caps = Image.new("RGBA", (16, 22))
    root_caps.paste(cap.crop((0, 0, 6, 22)), (0, 0))
    root_caps.paste(fill.crop((0, 0, 2, 22)), (6, 0))
    root_caps.paste(fill.crop((0, 0, 2, 22)), (8, 0))
    root_caps.paste(cap.crop((6, 0, 12, 22)), (10, 0))
    _, tiger_masks = pxm.decode(stock.get_data(PXM, 2028))
    base.set_data(
        PXM, 2028, pxm.encode(stock.get_data(PXM, 2028), [root_caps], tiger_masks)
    )
    changed.append((PXM, 2028))
    notes.append("root menu caps rebuilt from Puma corners/fill (16x22)")

    # Menu highlight fills.  Tiger draws selected menu-item and
    # Apple-title backgrounds from pxm#4340, whose Puma version is
    # white (Puma highlights via other tiles), which left white
    # selected text invisible on the popup.  Build the 4340 tile from
    # Puma's Menu Item Selected Fill (pxm#2063) row gradient sampled
    # to 8 rows, so stretched highlights keep Puma's row pattern.
    tiger_4340 = stock.get_data(PXM, 4340)
    _, masks_4340 = pxm.decode(tiger_4340)
    src2063, _ = pxm.decode(source.get_data(PXM, 2063))
    tile2063 = src2063[0].convert("RGBA")
    blue = Image.new("RGBA", (8, 8))
    for ty, sy in enumerate((0, 2, 5, 7, 10, 12, 15, 17)):
        color = tile2063.getpixel((4, sy))
        for tx in range(8):
            blue.putpixel((tx, ty), color)
    base.set_data(PXM, 4340, pxm.encode(tiger_4340, [blue], masks_4340))
    changed.append((PXM, 4340))
    notes.append("menu selected fill set to Puma highlight blue (pxm#4340)")

    # Selected-title pill tile: transplant Puma's blue gradient (the
    # generic control copy skips it: Puma has 2 states, Tiger 1).
    base.set_data(
        PXM,
        2062,
        pxm.transplant(stock.get_data(PXM, 2062), source.get_data(PXM, 2062)),
    )
    changed.append((PXM, 2062))
    notes.append("menu title selected fill transplanted from Puma (pxm#2062)")

    # Pattern brushes (plut entries with a ppat reference in the first
    # u16): copy Puma's entries and pattern resources.  Tiger's
    # dialog/menu background patterns are much fainter than Puma's
    # (e.g. the About window pinstripes); Puma pattern IDs do not
    # exist in Tiger's Extras, so add those resources.
    for plut_id, count in ((386, 55), (387, 5)):
        pdata = bytearray(base.get_data(b"plut", plut_id))
        sdata = source.get_data(b"plut", plut_id)
        for bid in range(1, count + 1):
            # Menu background brushes (54/55) stay Tiger: Puma's light
            # patterns overpaint the blue selected-title/item fills.
            if plut_id == 386 and bid in (54, 55):
                continue
            soff = 8 + (bid - 1) * 12
            entry = sdata[soff : soff + 12]
            ppat_id = struct.unpack_from(">h", entry, 0)[0]
            if ppat_id == 0:
                continue
            pdata[soff : soff + 12] = entry
            ppat_data = source.get_data(b"ppat", ppat_id)
            if base.find(b"ppat", ppat_id) is None:
                base.add(b"ppat", ppat_id, ppat_data)
            else:
                base.set_data(b"ppat", ppat_id, ppat_data)
            changed.append((b"ppat", ppat_id))
            pxm_id = struct.unpack_from(">h", entry, 8)[0]
            if pxm_id:
                pxm_data = source.get_data(PXM, pxm_id)
                if base.find(PXM, pxm_id) is None:
                    base.add(PXM, pxm_id, pxm_data)
                else:
                    base.set_data(PXM, pxm_id, pxm_data)
                changed.append((PXM, pxm_id))
        base.set_data(b"plut", plut_id, bytes(pdata))
        changed.append((b"plut", plut_id))
    notes.append("pattern brushes (plut#386/#387) and ppats copied from Puma")

    # Selected-title text brush (plut#386 entry 32: type0 + RGB u16s at
    # stride 12 from offset 8) -> white, matching Puma's white text on
    # the blue pill (Tiger's entry is a mid grey for its white pill).
    plut = bytearray(base.get_data(b"plut", 386))
    struct.pack_into(">HHH", plut, 8 + 31 * 12 + 2, 0xFFFF, 0xFFFF, 0xFFFF)
    base.set_data(b"plut", 386, bytes(plut))
    notes.append("selected title text brush (plut#386 entry 32) set white")

    bad = verify_untouched(stock, base, changed)
    if bad:
        raise SystemExit(f"unrequested resources changed: {bad[:10]!r}")

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "wb") as fh:
        fh.write(base.to_bytes())

    lines = [
        f"Puma source: {puma_path}",
        f"Tiger base:  {tiger_path}",
        f"Output:      {out_path} ({os.path.getsize(out_path)} bytes)",
        f"pxm# changed: {len(changed)}",
        *[f"  {line}" for line in notes],
    ]
    text = "\n".join(lines)
    print(text)
    return text


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "--puma",
        required=True,
        metavar="PATH",
        help="pristine Puma 10.1 Extras.rsrc (artwork source)",
    )
    ap.add_argument(
        "--tiger",
        required=True,
        metavar="PATH",
        help="pristine Tiger 10.4.11 Extras.rsrc (base resource file)",
    )
    ap.add_argument(
        "--out",
        required=True,
        metavar="PATH",
        help="output path for the merged Tiger-compatible Extras.rsrc",
    )
    ap.add_argument(
        "--report",
        metavar="PATH",
        help="optional path to write the merge report",
    )
    args = ap.parse_args()
    text = build(args.puma, args.tiger, args.out)
    if args.report:
        with open(args.report, "w") as fh:
            fh.write(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
