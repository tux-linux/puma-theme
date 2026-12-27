r"""32-bit `pxm#` decoder/encoder, plus the Tiger<-Puma remaps.

The pixel-format and state-remap logic is adapted from Caipe97's Aquafinder
(MIT): tools/pxm.py, tools/theme.py.  Aquafinder does the same job for
Jaguar (10.2) artwork on Panther/Tiger; here the source is Puma (10.1).
"""

from __future__ import annotations

import struct
from typing import Iterable, List, Optional, Sequence, Tuple

from PIL import Image

Box = Tuple[int, int, int, int]


def header(data: bytes) -> dict:
    ver, flags, top, left, bottom, right, depth = struct.unpack_from(">HH4hH", data, 0)
    count = struct.unpack_from(">H", data, 22)[0]
    return dict(ver=ver, flags=flags, top=top, left=left, bottom=bottom,
                right=right, w=right - left, h=bottom - top, depth=depth,
                count=count)


def _geom(data: bytes):
    h = header(data)
    w, height, count = h["w"], h["h"], h["count"]
    assert h["flags"] & 4, "only 32-bit (flags & 4) pxm# supported"
    row_bytes = ((w + 15) // 16) * 2
    mask_size = row_bytes * height
    image_size = w * height * 4
    n_masks = count if 24 + count * mask_size + count * image_size == len(data) else 1
    assert 24 + n_masks * mask_size + count * image_size == len(data), "pxm# size mismatch"
    return w, height, count, row_bytes, mask_size, image_size, n_masks


def decode(data: bytes) -> Tuple[List[Image.Image], List[Image.Image]]:
    """Return (RGBA images, 1-bit masks).  There is either one mask or one per state."""
    w, height, count, row_bytes, mask_size, image_size, n_masks = _geom(data)
    masks: List[Image.Image] = []
    for k in range(n_masks):
        mask = Image.new("1", (w, height))
        px = mask.load()
        base = 24 + k * mask_size
        for y in range(height):
            for x in range(w):
                if data[base + y * row_bytes + (x >> 3)] & (0x80 >> (x & 7)):
                    px[x, y] = 1
        masks.append(mask)
    images: List[Image.Image] = []
    base = 24 + n_masks * mask_size
    for k in range(count):
        off = base + k * image_size
        images.append(Image.frombytes("RGBA", (w, height), data[off:off + image_size]))
    return images, masks


def encode_mask(mask: Image.Image) -> bytes:
    w, height = mask.size
    row_bytes = ((w + 15) // 16) * 2
    out = bytearray(row_bytes * height)
    px = mask.load()
    for y in range(height):
        for x in range(w):
            if px[x, y]:
                out[y * row_bytes + (x >> 3)] |= 0x80 >> (x & 7)
    return bytes(out)


def encode(template: bytes, images: Sequence[Image.Image], masks: Sequence[Image.Image]) -> bytes:
    w, height, count, row_bytes, mask_size, image_size, n_masks = _geom(template)
    assert len(images) == count and len(masks) == n_masks
    out = bytearray(template[:24])
    for mask in masks:
        out += encode_mask(mask)
    for image in images:
        out += image.convert("RGBA").tobytes()
    assert len(out) == len(template), "encoded pxm# changed size"
    return bytes(out)


def transplant(base_data: bytes, source_data: bytes) -> bytes:
    """Take source pixels, keep the target (base) state count/layout.

    Extra target states reuse the source's first state, as Aquafinder does.
    Both resources must have the same canvas size.
    """
    hb, hs = header(base_data), header(source_data)
    assert (hb["w"], hb["h"]) == (hs["w"], hs["h"]), "pxm# canvas sizes differ"
    images, masks = decode(source_data)
    _, base_masks = decode(base_data)
    pick = [k if k < hs["count"] else 0 for k in range(hb["count"])]
    chosen_masks = [masks[min(k, len(masks) - 1)] for k in pick][:len(base_masks)]
    return encode(base_data, [images[k] for k in pick], chosen_masks)


def remap_button(base_data: bytes, source_data: bytes, *,
                 crop: Optional[Box] = None,
                 extra_states: Optional[Sequence[int]] = None) -> bytes:
    """Turn a legacy Aqua window-button pxm# into the art Tiger actually uses.

    Tiger's live buttons are 14x16 with more states than Puma's 19x19 art.
    Crop to the visible core (Aquafinder uses 15x16, which also restores
    Puma's 22 px spacing) and append the extra states from Puma's own frames.
    """
    hb, hs = header(base_data), header(source_data)
    images, masks = decode(source_data)
    if crop is not None:
        images = [im.crop(crop) for im in images]
        masks = [m.crop(crop) for m in masks]
    if hb["count"] > hs["count"]:
        if extra_states is None or len(extra_states) != hb["count"] - hs["count"]:
            raise ValueError("need %d extra states" % (hb["count"] - hs["count"]))
        pick = list(range(hs["count"])) + list(extra_states)
    else:
        pick = list(range(hb["count"]))

    head = bytearray(source_data[:24])
    if crop is not None:
        top, left, _, _ = struct.unpack_from(">4h", head, 4)
        struct.pack_into(">4h", head, 4, top, left,
                         top + crop[3] - crop[1], left + crop[2] - crop[0])
    struct.pack_into(">H", head, 22, hb["count"])
    out = bytearray(head)
    for mask in ([masks[0]] if len(masks) == 1 else [masks[k] for k in pick]):
        out += encode_mask(mask)
    for k in pick:
        out += images[k].convert("RGBA").tobytes()

    check, _ = decode(bytes(out))
    assert len(check) == hb["count"]
    return bytes(out)


__all__ = ["header", "decode", "encode", "encode_mask", "transplant", "remap_button"]
