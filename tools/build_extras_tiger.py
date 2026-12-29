#!/usr/bin/env python3
"""Build a Tiger (10.4) Extras.rsrc with Puma (10.1) artwork.

Tiger's live UI uses a different set of pxm# slots than Jaguar for window
chrome and controls (for example live large window buttons are 4690/4700/4710
and titlebars gained extra states).  This builder merges Puma artwork into
Tiger's Extras.rsrc using the Tiger-specific remaps validated in the earlier
Tiger 10.4 Puma theme investigation:

  * window titlebar/endcap states use tiles rendered by Puma itself
    (see transplant_titlebar and RENDERED_TILES below);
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
PUSH_EXTRA = [3]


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




# Titlebar tiles as rendered by Puma (see transplant_titlebar).  Caps are
# split constructions: Tiger draws each cap image unflipped at both window
# sides but only the outer 12 px survive (the fill tile overdraws the inner
# half), so cols 0-11 come from Puma's left-cap crop and cols 12-23 from its
# right-cap crop.  2004-class tiles come from Puma's Mail window captures
# (inactive: modal window on the desktop; active: test-app windows, whose
# active art is identical across classes); 2267-class tiles from the Puma
# test-app doc-window captures.  Fills are per-phase medians over the Puma
# fill strip (active/doc fills use the centre segment, since Puma's titlebar
# base has a width gradient an 8 px tile cannot reproduce).
RENDERED_TILES = {
    "fill2005": "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAWCAYAAAD9091gAAAA1klEQVR4nH2SwQ6DIAyGW6yJxPd/lT3AjjvuvhfYceISNLFLa0UGRA6S0vL3+4v4fL0ZGOqFAHLu5INYJGTZJZrnWSNEBG4o0bquqqBJk01iCEB93++nWlVz0Dh6YEZTOVqdO02f6V/a2ik4A9CyxIbHDFIYOMNPwMZM3g+Z+aqbzOGbCZZeESjGCA4RtoYD2ZUB0x2uZk3e+0K+cBFCuLa5zwHLZzhd9EQG6DLALcU0yBwYdUJnIisIQebA2qT1Y/29RcmhDJ3rLGP9j0KJnQN63G+XNn+TW3PXtfrHPAAAAABJRU5ErkJggg==",
    "fill2268": "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAWCAYAAAD9091gAAABBUlEQVR4nHVSQVLDMAxcKRuGmv9/hB9w5MS1T+COw8FhJMaS3aal6OJEu16tZMnH+dNFAHfAcRsCQCc4E8foadatJjRZ/dCkugHc95/AFIDhb3Bd17zW0V7v4iRVWEqBQOAB+ABGSRGw1i1SSTjazH/urYWyuYfShSoSIlyfeH8pzkliKS8HY7ip309+1y0JIZll0m5+s7UGg0GhMDgUAjODqMJhIMlQ7SY5VBRLlOpafC6nOw9zSJljrV8PwI4PQmv7P11kmotqGOrGVHM40aF55HmKt5htTa38ija3mEOO8Vpovon3fWjR2vFW7sUwyWWJ+rFFLsFT6xsURsD3t9cHe3SNX1/8h8I9TlPjAAAAAElFTkSuQmCC",
    "cap2267": "iVBORw0KGgoAAAANSUhEUgAAABgAAAAWCAYAAADafVyIAAADc0lEQVR4nK1VPY8URxB93VO9Hyy3Mnc6A7JPWByHAYEugcABJCDxT/xH/Evs2JYli8SJUwdOkANLhBghQ3jH7rLbPd2NqmpqZk5Omd3VzPT21Kt671WN+/6HX+t2fYapy3hw7ya+PT7C1YPLuDQjAA4VFQ4Odpyvd8O6c0AF+HS+jvj33Tn+/uc1/nr5CmdbgGZL0MfVGQ6/mODZk0e49fU+74c8NQpeLZgcDrWOg/N6xXIxxf3jQ/ndvX2E337/E6/fn4MmlPH08UN8c22JzccNSil9IAXSIOtNkutcKlC7tPnsOQXdy7dN0+D+8T7q8+/w0y9/gE7vHuPmV1eQc4ucswCMQapUAcSYLlRgGAzA931KtcI3Hqcnh3h0egJiznmjc17QOVtqSAIPAQtCQF+B914CcSJ83RfrIPfeeYl5eucG6Mv9SxI0EKFp9E8OLhlCn6tckc8CUCTbUcRuo2kyYhZH15ag+TSgbVukmJBLkY1asgpcSsHbt29w5eC6AnR1daz0gisLThKgpkEIAXvzABJxSkUuGW1qR9Rw5hVtm/D+3X9Y7B30AOasHkBK0PXuK3R734DJFt6Yd/O0icbZsPjeASFwXwDV+Y6CYY9Z2GgSLfnjABKXeIfJbIpQJ70T+MzUlZyxt3cZi8VisKkEU62sO/re6PtF18jcYBqon3WNg6/XKyFltV5rxibCWNFOA9OFiOTHlZBlyhrEXRw0qECbW8TdTvojxtiLaxRqn7Ax/Ng82gvOK5A2o5c/WHn2/GDHCgoBviGxsVFknNtYsVnVa+G90M6JEWfOnTfzM/V8Ldb4yLnIxu12i/l8rgCDyeRgA/SWlXvVxsoVDXKbEVOUgKilA2L7FuziTvT48GHVuUgtyhZmijicCWtCN1zxJEg/kHg9typ0itq1nc8VpIpYpkEZyau2vFgS0yMrEXATBxIfdwNMZpAvkpF1c8N8OodUVCfXjWgbdr2tx/yLq7qYnDnzPJvNuik5jGOuhmGmOWOXrLGGgFqJvR9M5IEu1lc0SCmpVXMeRq5vRPDagW52NuwGerh6Nuh4vDASV00U4D1TVPQdwALHlIQC9VC60KUptv+zqQ0e63xZ5cqIZPw4RyDhC4oaGgID6hhQILUdsAwkgVab1AMIvewjzaozE/cAB9f3BL34+ceLxv7MxyfMbCvXZH8h1AAAAABJRU5ErkJggg==",
    "cap2004": "iVBORw0KGgoAAAANSUhEUgAAABgAAAAWCAYAAADafVyIAAAC/ElEQVR4nK1VPYsUQRB91V0zu3uHBxqIiWukB56Zibk/yp/hr/AHCF4ogpEgmigiCgYiKFwiuON5OzvdUh+93aOGNrs7H11d9erVq1p68PA0nxyvsb52hKPDBZDlk0Eg6PKL3uQM7oLayDI7exzOR3w5+4F3Hz7j1ZuPGEZCvzoCvX7/Ta1yziAyt1lOzN6ROpPF7AFkP9k7ohkSvP10htOnL/D1+wX4/Nc5pmmqzt3UQdpqAnYc9y8ViALKoCAGAoBxvL6MfP8eHj1+Bp52E6Y0KWy1Lz8GC3rYQwqInAyMLLkmyUIedxkhBMNChNs3ruDunZvgGKP5Koca9CVpCVL2YyAL5Hss9OXkT9AgQX0STm6twcvlEkHSg6CZ9kaF/5SS0ef3EkAcyH1BrFxJUM22Arx+9RJ4GAblL6c0Y17vkgSxXEqRYwg1Pa+NZpQdmNv0fY/DBYPH3ejO5UCaU5VLwEraFJvaUGhULFlKcAL1nQpHAloNolGCrHAqMpQaVNAhGv+WmFu4rjVgIHGK4Ht8sFoZQuev6Ftpy65zdybPUcC0AvCm1DJ4LUOwImuAn8PgfKR9QWvWZPQ1zWaCqPu1D0oDErqu137Q73a7VZlZodKs2fY95oHESRPfz5jatHU0a7lGtZWWZO7YONRGc4X8sUjQR6PrXxk0SlXnxU5kzwerA+Q8/cV3q+2yrB8w72zZqFU3qlxRcpQ3m413YsnCEbs0qQ1C1sllshb66jIVMnfaB6JQvtAaTJVn86pORcdt4U1FNUBpQNu3rEJgRS+1XSwW4K7rkJNIL4NinKGVvmjHhgaQDGaoTdZiZwmYRMs5Xix6H71GUeG/pYaMeB0dQf4PUh3fzvy8Bk7VlBJ42AzISHtKytgwOqJS1KSEEAPI9S69o0OwASIqkkbr+t5GxXbcWsHUqHyNgnEcvUdMvupzzAj6XO1qP0if7BC7TieuBpC5oWNaQdhYbnTpCnNZyhiQWdRKd//fXc4Roo8KYYNfPn8yK9j/Xr8B+imV4uTcJEsAAAAASUVORK5CYII=",
    "cap_active": "iVBORw0KGgoAAAANSUhEUgAAABgAAAAWCAYAAADafVyIAAADc0lEQVR4nK1VPY8URxB93VO9Hyy3Mnc6A7JPWByHAYEugcABJCDxT/xH/Evs2JYli8SJUwdOkANLhBghQ3jH7rLbPd2NqmpqZk5Omd3VzPT21Kt671WN+/6HX+t2fYapy3hw7ya+PT7C1YPLuDQjAA4VFQ4Odpyvd8O6c0AF+HS+jvj33Tn+/uc1/nr5CmdbgGZL0MfVGQ6/mODZk0e49fU+74c8NQpeLZgcDrWOg/N6xXIxxf3jQ/ndvX2E337/E6/fn4MmlPH08UN8c22JzccNSil9IAXSIOtNkutcKlC7tPnsOQXdy7dN0+D+8T7q8+/w0y9/gE7vHuPmV1eQc4ucswCMQapUAcSYLlRgGAzA931KtcI3Hqcnh3h0egJiznmjc17QOVtqSAIPAQtCQF+B914CcSJ83RfrIPfeeYl5eucG6Mv9SxI0EKFp9E8OLhlCn6tckc8CUCTbUcRuo2kyYhZH15ag+TSgbVukmJBLkY1asgpcSsHbt29w5eC6AnR1daz0gisLThKgpkEIAXvzABJxSkUuGW1qR9Rw5hVtm/D+3X9Y7B30AOasHkBK0PXuK3R734DJFt6Yd/O0icbZsPjeASFwXwDV+Y6CYY9Z2GgSLfnjABKXeIfJbIpQJ70T+MzUlZyxt3cZi8VisKkEU62sO/re6PtF18jcYBqon3WNg6/XKyFltV5rxibCWNFOA9OFiOTHlZBlyhrEXRw0qECbW8TdTvojxtiLaxRqn7Ax/Ng82gvOK5A2o5c/WHn2/GDHCgoBviGxsVFknNtYsVnVa+G90M6JEWfOnTfzM/V8Ldb4yLnIxu12i/l8rgCDyeRgA/SWlXvVxsoVDXKbEVOUgKilA2L7FuziTvT48GHVuUgtyhZmijicCWtCN1zxJEg/kHg9typ0itq1nc8VpIpYpkEZyau2vFgS0yMrEXATBxIfdwNMZpAvkpF1c8N8OodUVCfXjWgbdr2tx/yLq7qYnDnzPJvNuik5jGOuhmGmOWOXrLGGgFqJvR9M5IEu1lc0SCmpVXMeRq5vRPDagW52NuwGerh6Nuh4vDASV00U4D1TVPQdwALHlIQC9VC60KUptv+zqQ0e63xZ5cqIZPw4RyDhC4oaGgID6hhQILUdsAwkgVab1AMIvewjzaozE/cAB9f3BL34+ceLxv7MxyfMbCvXZH8h1AAAAABJRU5ErkJggg==",
    "fill_active": "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAWCAYAAAD9091gAAABBUlEQVR4nHVSQVLDMAxcKRuGmv9/hB9w5MS1T+COw8FhJMaS3aal6OJEu16tZMnH+dNFAHfAcRsCQCc4E8foadatJjRZ/dCkugHc95/AFIDhb3Bd17zW0V7v4iRVWEqBQOAB+ABGSRGw1i1SSTjazH/urYWyuYfShSoSIlyfeH8pzkliKS8HY7ip309+1y0JIZll0m5+s7UGg0GhMDgUAjODqMJhIMlQ7SY5VBRLlOpafC6nOw9zSJljrV8PwI4PQmv7P11kmotqGOrGVHM40aF55HmKt5htTa38ija3mEOO8Vpovon3fWjR2vFW7sUwyWWJ+rFFLsFT6xsURsD3t9cHe3SNX1/8h8I9TlPjAAAAAElFTkSuQmCC",
    "piece2216": "iVBORw0KGgoAAAANSUhEUgAAAAwAAAAICAYAAADN5B7xAAAA3UlEQVR4nFWQwWoCQQyG/8wEtqKUZQ+1h6WIW1jqwV48CaUH6aP0SfpAPppQ0RVnMymZWS2bQyYkf5IvQ98/e1xOvyhYsH5barusMa9mmBQMM6LkAWh6+Xw84Kl8wNfnVl/rCgoFmcrqgwyWA6UaFxx197HB4vkRXddBYhwJcLe8hd9XDZq6RN8LeukhIlDNKGrByAjcNi8JwTkHZoYjN0y+cVv0v43n1TQ1MHt474cjs9ZEowGq4EnhE04I14RDJtA4fAqlYRkt38XmogiiRIQQ7rQmuqE4W2uNUfEHr85fAWx6n4EAAAAASUVORK5CYII=",
    "piece2217": "iVBORw0KGgoAAAANSUhEUgAAABAAAAAICAYAAADwdn+XAAABGklEQVR4nE2RMUsDQRCF3+zMnSSioIWdsVJB7Wzs/a3+AAtLsTRNihCxUFARwSKNeBwSs3cr83YlmWOPnZ153+zMynj2lgAghMAlIvDP9xAgiMAT2p8lPuYNHp/eMZk9S7sU1INtyP30NWWxQCRAQgFogCsJFC/BH+3hZY6b27F8fi1gbdsySU0pzAK/gQvyPqVEsAPNDMejHaTLi3R1fScWY2RS3/dFsGrHV/L7Oyum7LsrgpODXZyfHSarqmqt5xVAyjyCOMTh2QhWZez0aAQbDgfsXUs1B6gZk1U1H5QAWwE7oe3vbcG+m4aTZtX1GWjxOVwX5+ou9mJ1XWNzw2Dxd0G6H3LW/08ZHaqE50B+Jc6prtB1Hdv+A9jyT/KQkvFSAAAAAElFTkSuQmCC",
    "piece2210": "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAQCAIAAACk6KkqAAAA00lEQVR4nGWQwVEFMQxDZSfLbv89UAJnKuBMB/Tw40hinOFGDpmMPNaLFF/fP5LWKpKRYQkwgIkIUiRr11EBCxETdmaMMWTFSNtw9MBG5rifcXG2iR0AAtM2yb33roVoH0nRVgGKm3utZbfUN85GIGDMq3loSPavJOfI57nhN5utNwLzeKpq7Sr7hDjDedTa5KsZbIYOA0Bmgriuy8pOMYbtSW4g7vtWP3wC+i8gWVXFvQ25i0hLUxYliqvWWfAp0bNDABk5x5B4mo1O/vnx3o3+O7/ko8PtaVO9HgAAAABJRU5ErkJggg==",
    "piece2208": "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAMCAIAAADQ/GvKAAAAoUlEQVR4nE2PwXEDMQwDAR0v7r+EFJCfa8kzBaSDSALg4TnOBPpoKHKX4ufXt7TXWraRgIwNsghIsjznTAyQJJBy0jeizuoJIACBsnUcxxgDYOJuSp9CsLXnXJJiX/VOOW6zNOcPEo6RC1h5Oc46L/lvyvLguL3dgtjuFr5QknZHRJyMi1buF29prfmkPzfuDwY5OFCnrVY2K3X/eP8T/s8Deb2HDhxTPD4AAAAASUVORK5CYII=",
}

def _rendered(name):
    import base64, io
    from PIL import Image as _Image
    return _Image.open(io.BytesIO(base64.b64decode(RENDERED_TILES[name]))).convert("RGBA")


def transplant_titlebar(base_data, source_data, rid):
    """Titlebar transplant with Puma-rendered cap/fill states.

    Tiger's __ThemeImageDrawMultiple draws pxm# images opaquely (verified
    with an alpha-128 red test tile rendering pure red), while Puma's
    titlebar art is semi-transparent premultiplied art composited over its
    per-window base gradient.  Transplanting the raw premultiplied pixels
    therefore renders far too dark/grey on Tiger.  The cap/fill states
    (2004/2005/2267/2268) instead use opaque tiles extracted from Puma's
    own rendered titlebars, which reproduce Puma's caps exact-pixel and
    fills to within the base-gradient error an 8 px tile allows.
    Util-window pieces (2216/2217/2210/2208) are opaque stripe art in
    Puma with identical active/inactive rendering, so they transplant the
    Puma source art for every state.  Masks come from the Puma source.
    """
    hb, hs = pxm.header(base_data), pxm.header(source_data)
    src_images, src_masks = pxm.decode(source_data)
    base_images, base_masks = pxm.decode(base_data)
    rendered = {
        2004: "cap2004", 2005: "fill2005", 2267: "cap2267", 2268: "fill2268",
        2216: "piece2216", 2217: "piece2217", 2210: "piece2210", 2208: "piece2208",
    }
    imgs = []
    masks = []
    active_rendered = {2004: "cap_active", 2005: "fill_active", 2267: "cap_active", 2268: "fill_active"}
    for k in range(hb["count"]):
        if k == 0 and rid in active_rendered:
            imgs.append(_rendered(active_rendered[rid]))
            masks.append(src_masks[0])
        elif k == 0:
            imgs.append(src_images[0])
            masks.append(src_masks[0])
        else:
            if rid in (2216, 2217, 2210, 2208):
                # V23: util pieces are opaque stripe art, Puma active==inactive;
                # use Puma source art for every state.
                im = src_images[0]
            else:
                im = _rendered(rendered[rid])
            pass  # V20: keep rendered tile alpha (opaque) - no source-alpha copy
            imgs.append(im)
            masks.append(src_masks[min(1, len(src_masks) - 1)] if hs["count"] >= 2 else src_masks[0])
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
            data = pxm.remap_button(
                target.data, ref.data, extra_states=PUSH_EXTRA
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
