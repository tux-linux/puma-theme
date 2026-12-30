#!/usr/bin/env python3
r"""Build a Jaguar (10.2) Extras.rsrc with Puma (10.1) artwork.

The first pass transplants every Puma pxm# resource whose canvas geometry
matches Jaguar's slot.  Slots that share a canvas but have more states in
Jaguar reuse the Puma frames; slots whose canvas dimensions changed are
reported and left untouched (they need an explicit crop/remap).

Usage:
  python3 tools/build_extras.py --puma PUMA.rsrc --jaguar JAGUAR.rsrc \
      --out Extras.rsrc [--report report.txt]
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import pxm  # noqa: E402
from rsrc import Rsrc  # noqa: E402

PXM = b"pxm#"


# Titlebar cap/fill tiles as rendered by Puma (same extraction as the
# Tiger builder: split-construction caps, centre/median fills, opaque
# alpha).  Jaguar composites premultiplied art over its own darker
# titlebar base, so transplanted Puma art renders ~8 counts too dark;
# opaque rendered tiles reproduce Puma's titlebars directly.
RENDERED_TILES = {
    "fill2005": "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAWCAYAAAD9091gAAAA1klEQVR4nH2SwQ6DIAyGW6yJxPd/lT3AjjvuvhfYceISNLFLa0UGRA6S0vL3+4v4fL0ZGOqFAHLu5INYJGTZJZrnWSNEBG4o0bquqqBJk01iCEB93++nWlVz0Dh6YEZTOVqdO02f6V/a2ik4A9CyxIbHDFIYOMNPwMZM3g+Z+aqbzOGbCZZeESjGCA4RtoYD2ZUB0x2uZk3e+0K+cBFCuLa5zwHLZzhd9EQG6DLALcU0yBwYdUJnIisIQebA2qT1Y/29RcmhDJ3rLGP9j0KJnQN63G+XNn+TW3PXtfrHPAAAAABJRU5ErkJggg==",
    "fill2268": "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAWCAYAAAD9091gAAABBUlEQVR4nHVSQVLDMAxcKRuGmv9/hB9w5MS1T+COw8FhJMaS3aal6OJEu16tZMnH+dNFAHfAcRsCQCc4E8foadatJjRZ/dCkugHc95/AFIDhb3Bd17zW0V7v4iRVWEqBQOAB+ABGSRGw1i1SSTjazH/urYWyuYfShSoSIlyfeH8pzkliKS8HY7ip309+1y0JIZll0m5+s7UGg0GhMDgUAjODqMJhIMlQ7SY5VBRLlOpafC6nOw9zSJljrV8PwI4PQmv7P11kmotqGOrGVHM40aF55HmKt5htTa38ija3mEOO8Vpovon3fWjR2vFW7sUwyWWJ+rFFLsFT6xsURsD3t9cHe3SNX1/8h8I9TlPjAAAAAElFTkSuQmCC",
    "cap2267": "iVBORw0KGgoAAAANSUhEUgAAABgAAAAWCAYAAADafVyIAAADc0lEQVR4nK1VPY8URxB93VO9Hyy3Mnc6A7JPWByHAYEugcABJCDxT/xH/Evs2JYli8SJUwdOkANLhBghQ3jH7rLbPd2NqmpqZk5Omd3VzPT21Kt671WN+/6HX+t2fYapy3hw7ya+PT7C1YPLuDQjAA4VFQ4Odpyvd8O6c0AF+HS+jvj33Tn+/uc1/nr5CmdbgGZL0MfVGQ6/mODZk0e49fU+74c8NQpeLZgcDrWOg/N6xXIxxf3jQ/ndvX2E337/E6/fn4MmlPH08UN8c22JzccNSil9IAXSIOtNkutcKlC7tPnsOQXdy7dN0+D+8T7q8+/w0y9/gE7vHuPmV1eQc4ucswCMQapUAcSYLlRgGAzA931KtcI3Hqcnh3h0egJiznmjc17QOVtqSAIPAQtCQF+B914CcSJ83RfrIPfeeYl5eucG6Mv9SxI0EKFp9E8OLhlCn6tckc8CUCTbUcRuo2kyYhZH15ag+TSgbVukmJBLkY1asgpcSsHbt29w5eC6AnR1daz0gisLThKgpkEIAXvzABJxSkUuGW1qR9Rw5hVtm/D+3X9Y7B30AOasHkBK0PXuK3R734DJFt6Yd/O0icbZsPjeASFwXwDV+Y6CYY9Z2GgSLfnjABKXeIfJbIpQJ70T+MzUlZyxt3cZi8VisKkEU62sO/re6PtF18jcYBqon3WNg6/XKyFltV5rxibCWNFOA9OFiOTHlZBlyhrEXRw0qECbW8TdTvojxtiLaxRqn7Ax/Ng82gvOK5A2o5c/WHn2/GDHCgoBviGxsVFknNtYsVnVa+G90M6JEWfOnTfzM/V8Ldb4yLnIxu12i/l8rgCDyeRgA/SWlXvVxsoVDXKbEVOUgKilA2L7FuziTvT48GHVuUgtyhZmijicCWtCN1zxJEg/kHg9typ0itq1nc8VpIpYpkEZyau2vFgS0yMrEXATBxIfdwNMZpAvkpF1c8N8OodUVCfXjWgbdr2tx/yLq7qYnDnzPJvNuik5jGOuhmGmOWOXrLGGgFqJvR9M5IEu1lc0SCmpVXMeRq5vRPDagW52NuwGerh6Nuh4vDASV00U4D1TVPQdwALHlIQC9VC60KUptv+zqQ0e63xZ5cqIZPw4RyDhC4oaGgID6hhQILUdsAwkgVab1AMIvewjzaozE/cAB9f3BL34+ceLxv7MxyfMbCvXZH8h1AAAAABJRU5ErkJggg==",
    "cap2004": "iVBORw0KGgoAAAANSUhEUgAAABgAAAAWCAYAAADafVyIAAAC/ElEQVR4nK1VPYsUQRB91V0zu3uHBxqIiWukB56Zibk/yp/hr/AHCF4ogpEgmigiCgYiKFwiuON5OzvdUh+93aOGNrs7H11d9erVq1p68PA0nxyvsb52hKPDBZDlk0Eg6PKL3uQM7oLayDI7exzOR3w5+4F3Hz7j1ZuPGEZCvzoCvX7/Ta1yziAyt1lOzN6ROpPF7AFkP9k7ohkSvP10htOnL/D1+wX4/Nc5pmmqzt3UQdpqAnYc9y8ViALKoCAGAoBxvL6MfP8eHj1+Bp52E6Y0KWy1Lz8GC3rYQwqInAyMLLkmyUIedxkhBMNChNs3ruDunZvgGKP5Koca9CVpCVL2YyAL5Hss9OXkT9AgQX0STm6twcvlEkHSg6CZ9kaF/5SS0ef3EkAcyH1BrFxJUM22Arx+9RJ4GAblL6c0Y17vkgSxXEqRYwg1Pa+NZpQdmNv0fY/DBYPH3ejO5UCaU5VLwEraFJvaUGhULFlKcAL1nQpHAloNolGCrHAqMpQaVNAhGv+WmFu4rjVgIHGK4Ht8sFoZQuev6Ftpy65zdybPUcC0AvCm1DJ4LUOwImuAn8PgfKR9QWvWZPQ1zWaCqPu1D0oDErqu137Q73a7VZlZodKs2fY95oHESRPfz5jatHU0a7lGtZWWZO7YONRGc4X8sUjQR6PrXxk0SlXnxU5kzwerA+Q8/cV3q+2yrB8w72zZqFU3qlxRcpQ3m413YsnCEbs0qQ1C1sllshb66jIVMnfaB6JQvtAaTJVn86pORcdt4U1FNUBpQNu3rEJgRS+1XSwW4K7rkJNIL4NinKGVvmjHhgaQDGaoTdZiZwmYRMs5Xix6H71GUeG/pYaMeB0dQf4PUh3fzvy8Bk7VlBJ42AzISHtKytgwOqJS1KSEEAPI9S69o0OwASIqkkbr+t5GxXbcWsHUqHyNgnEcvUdMvupzzAj6XO1qP0if7BC7TieuBpC5oWNaQdhYbnTpCnNZyhiQWdRKd//fXc4Roo8KYYNfPn8yK9j/Xr8B+imV4uTcJEsAAAAASUVORK5CYII=",
    "cap_active": "iVBORw0KGgoAAAANSUhEUgAAABgAAAAWCAYAAADafVyIAAADc0lEQVR4nK1VPY8URxB93VO9Hyy3Mnc6A7JPWByHAYEugcABJCDxT/xH/Evs2JYli8SJUwdOkANLhBghQ3jH7rLbPd2NqmpqZk5Omd3VzPT21Kt671WN+/6HX+t2fYapy3hw7ya+PT7C1YPLuDQjAA4VFQ4Odpyvd8O6c0AF+HS+jvj33Tn+/uc1/nr5CmdbgGZL0MfVGQ6/mODZk0e49fU+74c8NQpeLZgcDrWOg/N6xXIxxf3jQ/ndvX2E337/E6/fn4MmlPH08UN8c22JzccNSil9IAXSIOtNkutcKlC7tPnsOQXdy7dN0+D+8T7q8+/w0y9/gE7vHuPmV1eQc4ucswCMQapUAcSYLlRgGAzA931KtcI3Hqcnh3h0egJiznmjc17QOVtqSAIPAQtCQF+B914CcSJ83RfrIPfeeYl5eucG6Mv9SxI0EKFp9E8OLhlCn6tckc8CUCTbUcRuo2kyYhZH15ag+TSgbVukmJBLkY1asgpcSsHbt29w5eC6AnR1daz0gisLThKgpkEIAXvzABJxSkUuGW1qR9Rw5hVtm/D+3X9Y7B30AOasHkBK0PXuK3R734DJFt6Yd/O0icbZsPjeASFwXwDV+Y6CYY9Z2GgSLfnjABKXeIfJbIpQJ70T+MzUlZyxt3cZi8VisKkEU62sO/re6PtF18jcYBqon3WNg6/XKyFltV5rxibCWNFOA9OFiOTHlZBlyhrEXRw0qECbW8TdTvojxtiLaxRqn7Ax/Ng82gvOK5A2o5c/WHn2/GDHCgoBviGxsVFknNtYsVnVa+G90M6JEWfOnTfzM/V8Ldb4yLnIxu12i/l8rgCDyeRgA/SWlXvVxsoVDXKbEVOUgKilA2L7FuziTvT48GHVuUgtyhZmijicCWtCN1zxJEg/kHg9typ0itq1nc8VpIpYpkEZyau2vFgS0yMrEXATBxIfdwNMZpAvkpF1c8N8OodUVCfXjWgbdr2tx/yLq7qYnDnzPJvNuik5jGOuhmGmOWOXrLGGgFqJvR9M5IEu1lc0SCmpVXMeRq5vRPDagW52NuwGerh6Nuh4vDASV00U4D1TVPQdwALHlIQC9VC60KUptv+zqQ0e63xZ5cqIZPw4RyDhC4oaGgID6hhQILUdsAwkgVab1AMIvewjzaozE/cAB9f3BL34+ceLxv7MxyfMbCvXZH8h1AAAAABJRU5ErkJggg==",
    "fill_active": "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAWCAYAAAD9091gAAABBUlEQVR4nHVSQVLDMAxcKRuGmv9/hB9w5MS1T+COw8FhJMaS3aal6OJEu16tZMnH+dNFAHfAcRsCQCc4E8foadatJjRZ/dCkugHc95/AFIDhb3Bd17zW0V7v4iRVWEqBQOAB+ABGSRGw1i1SSTjazH/urYWyuYfShSoSIlyfeH8pzkliKS8HY7ip309+1y0JIZll0m5+s7UGg0GhMDgUAjODqMJhIMlQ7SY5VBRLlOpafC6nOw9zSJljrV8PwI4PQmv7P11kmotqGOrGVHM40aF55HmKt5htTa38ija3mEOO8Vpovon3fWjR2vFW7sUwyWWJ+rFFLsFT6xsURsD3t9cHe3SNX1/8h8I9TlPjAAAAAElFTkSuQmCC",
}
TITLEBAR_TILES = {
    2004: ("cap_active", "cap2004"),
    2005: ("fill_active", "fill2005"),
    2267: ("cap_active", "cap2267"),
    2268: ("fill_active", "fill2268"),
}


def _rendered(name):
    import base64, io
    from PIL import Image as _Image
    return _Image.open(io.BytesIO(base64.b64decode(RENDERED_TILES[name]))).convert("RGBA")


def _titlebar_data(base_data, source_data, rid):
    hb, hs = pxm.header(base_data), pxm.header(source_data)
    src_images, src_masks = pxm.decode(source_data)
    _, base_masks = pxm.decode(base_data)
    active_name, inactive_name = TITLEBAR_TILES[rid]
    imgs = []
    masks = []
    for k in range(hb["count"]):
        imgs.append(_rendered(active_name if k == 0 else inactive_name))
        masks.append(src_masks[min(k, len(src_masks) - 1)])
    masks = masks[:len(base_masks)]
    while len(masks) < len(base_masks):
        masks.append(masks[-1])
    return pxm.encode(base_data, imgs, masks)


def build(puma_path: str, jaguar_path: str, out_path: str):
    puma = Rsrc.load(puma_path)
    jag = Rsrc.load(jaguar_path)
    before = Rsrc.load(jaguar_path)

    direct = []
    transplanted = []
    geometry_skipped = []
    missing = []

    for ref in puma.refs.get(PXM, []):
        rid = ref.id
        target = jag.find(PXM, rid)
        if target is None:
            missing.append(rid)
            continue
        hs = pxm.header(ref.data)
        hb = pxm.header(target.data)
        if (hs["w"], hs["h"]) == (hb["w"], hb["h"]):
            if hs["count"] == hb["count"]:
                data = ref.data
                direct.append(rid)
            else:
                data = pxm.transplant(target.data, ref.data)
                transplanted.append((rid, hs["count"], hb["count"]))
            jag.set_data(PXM, rid, data)
        else:
            geometry_skipped.append(
                (rid, puma.name_of(ref), f"{hs['w']}x{hs['h']}x{hs['count']}",
                 f"{hb['w']}x{hb['h']}x{hb['count']}")
            )

    # NOTE: the titlebar tiles (2004/2005/2267/2268) intentionally keep the
    # direct Puma copy above.  Puma's and Jaguar's stock tiles for these IDs
    # are pixel-identical (verified: 0 differing pixels in both states), so
    # no transplant is needed.  An earlier experiment overrode them with
    # "rendered" cap/fill tiles extracted over a blue desktop; those tiles
    # have opaque desktop-blue pixels baked into the corners (alpha 255
    # everywhere, blue RGBs at the apex), which broke the rounded window
    # corners (square dark notches) and blue-shifted the titlebar tone.
    # RENDERED_TILES/_titlebar_data below are kept only as a record of that
    # failed experiment; do not re-enable without fixing the corner alpha.

    # Verify nothing outside pxm# changed.
    for rtype in before.types:
        if rtype == PXM:
            continue
        for ref in before.refs[rtype]:
            other = jag.find(rtype, ref.id)
            if other is None or other.data != ref.data:
                raise SystemExit(f"unexpected change in {rtype!r} {ref.id}")

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "wb") as fh:
        fh.write(jag.to_bytes())

    jag_only = sorted(set(jag.ids(PXM)) - set(puma.ids(PXM)))
    report = []
    report.append(f"Puma source: {puma_path}")
    report.append(f"Jaguar base: {jaguar_path}")
    report.append(f"Output:      {out_path} ({os.path.getsize(out_path)} bytes)")
    report.append(f"pxm# copied directly (same w/h/count): {len(direct)}")
    report.append(f"pxm# transplanted (same w/h, extra Jag states): {len(transplanted)}")
    for rid, pc, jc in transplanted:
        report.append(f"  {rid}: Puma {pc} states -> Jaguar {jc} states")
    report.append(f"pxm# geometry mismatches left as Jaguar: {len(geometry_skipped)}")
    for rid, name, ps, js in geometry_skipped:
        report.append(f"  {rid} {name}: Puma {ps} vs Jaguar {js}")
    report.append(f"pxm# present only in Puma: {len(missing)}")
    report.append(f"pxm# present only in Jaguar: {len(jag_only)} (kept as Jaguar)")
    text = "\n".join(report)
    print(text)
    return text


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Checks that every non-pxm# resource in the Jaguar input is left\n"
            "byte-identical and verifies known Puma/Jaguar resource overlaps.\n"
        ),
    )
    ap.add_argument(
        "--puma",
        required=True,
        metavar="PATH",
        help="pristine Puma 10.1 Extras.rsrc (artwork source)",
    )
    ap.add_argument(
        "--jaguar",
        required=True,
        metavar="PATH",
        help="pristine Jaguar 10.2 Extras.rsrc (base resource file)",
    )
    ap.add_argument(
        "--out",
        required=True,
        metavar="PATH",
        help="output path for the merged Jaguar-compatible Extras.rsrc",
    )
    ap.add_argument(
        "--report",
        metavar="PATH",
        help="optional path to write the merge report",
    )
    args = ap.parse_args()
    text = build(args.puma, args.jaguar, args.out)
    if args.report:
        with open(args.report, "w") as fh:
            fh.write(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
