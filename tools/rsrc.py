r"""Classic Mac flat resource-fork reader/writer.

Only flat resource files are supported (resource header at offset 0), which is
what HIToolbox's Extras.rsrc, Finder.rsrc and ShapeShifter guiKit payloads use.

The writer can reproduce Apple's files byte-for-byte.  That property is covered
by the test-suite and is what makes ID-level merging safe: everything we do not
touch is emitted exactly as it was read.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


class ResourceError(Exception):
    pass


@dataclass
class Ref:
    id: int
    name_off: int
    attrs: int
    handle: bytes
    data: bytes = b""
    # Position in the original data area, used to keep data ordering stable.
    data_order: int = 0
    orig_off: int = 0


def _pascal(s: str) -> bytes:
    b = s.encode("mac_roman", "replace")
    if len(b) > 255:
        raise ValueError("resource name too long")
    return bytes([len(b)]) + b


def _unpascal(b: bytes) -> str:
    return b.decode("mac_roman", "replace")


class Rsrc:
    """A parsed flat resource file."""

    def __init__(self) -> None:
        self.data_off = 256
        self.preamble = b""
        self.map_mid = b"\0" * 8  # next-map handle, file ref, attrs
        self._zero_map_header = True
        self.nameblob = b""
        self.types: List[bytes] = []
        self.refs: Dict[bytes, List[Ref]] = {}
        self._next_order = 0

    # ------------------------------------------------------------------ load
    @classmethod
    def load(cls, path: str) -> "Rsrc":
        with open(path, "rb") as fh:
            return cls.from_bytes(fh.read())

    @classmethod
    def from_bytes(cls, buf: bytes) -> "Rsrc":
        if len(buf) < 16:
            raise ResourceError("file too short")
        data_off, map_off, data_len, map_len = struct.unpack(">IIII", buf[:16])
        if data_off < 16 or map_off + map_len > len(buf) or map_off < 16:
            raise ResourceError("bad resource header")

        self = cls()
        self.data_off = data_off
        self.preamble = buf[:data_off]
        self.map_mid = buf[map_off + 16:map_off + 24]
        self._zero_map_header = not any(buf[map_off:map_off + 16])

        tl_off, nl_off = struct.unpack(">HH", buf[map_off + 24:map_off + 28])
        tl = map_off + tl_off
        nl = map_off + nl_off
        self.nameblob = buf[nl:map_off + map_len]

        ntypes = struct.unpack(">H", buf[tl:tl + 2])[0] + 1
        p = tl + 2
        for _ in range(ntypes):
            rtype = buf[p:p + 4]
            count = struct.unpack(">H", buf[p + 4:p + 6])[0] + 1
            ref_list_off = struct.unpack(">H", buf[p + 6:p + 8])[0]
            p += 8
            q = tl + ref_list_off
            refs: List[Ref] = []
            for _ in range(count):
                rid, name_off = struct.unpack(">hH", buf[q:q + 4])
                attrs = buf[q + 4]
                doff = int.from_bytes(buf[q + 5:q + 8], "big")
                handle = buf[q + 8:q + 12]
                q += 12
                start = data_off + doff
                dlen = struct.unpack(">I", buf[start:start + 4])[0]
                data = buf[start + 4:start + 4 + dlen]
                refs.append(Ref(rid, name_off, attrs, handle, data, 0, doff))
            self.types.append(rtype)
            self.refs[rtype] = refs

        # Remember original data-area order so round-trips stay byte-identical
        # and so replacements never reorder unrelated resources.
        ordered = sorted(
            (r for t in self.types for r in self.refs[t]),
            key=lambda r: r.orig_off,
        )
        for i, ref in enumerate(ordered):
            ref.data_order = i
        self._next_order = len(ordered)
        return self

    # --------------------------------------------------------------- helpers
    def find(self, rtype: bytes, rid: int) -> Optional[Ref]:
        for ref in self.refs.get(rtype, ()):
            if ref.id == rid:
                return ref
        return None

    def get_data(self, rtype: bytes, rid: int) -> bytes:
        ref = self.find(rtype, rid)
        if ref is None:
            raise KeyError((rtype, rid))
        return ref.data

    def ids(self, rtype: bytes) -> List[int]:
        return [r.id for r in self.refs.get(rtype, ())]

    def set_data(self, rtype: bytes, rid: int, data: bytes) -> None:
        ref = self.find(rtype, rid)
        if ref is None:
            raise KeyError((rtype, rid))
        ref.data = data

    def add(self, rtype: bytes, rid: int, data: bytes, name: Optional[str] = None,
            attrs: int = 0) -> Ref:
        if self.find(rtype, rid) is not None:
            raise KeyError("duplicate resource %r %d" % (rtype, rid))
        if rtype not in self.refs:
            self.types.append(rtype)
            self.refs[rtype] = []
        name_off = 0xFFFF
        if name:
            name_off = len(self.nameblob)
            self.nameblob += _pascal(name)
        ref = Ref(rid, name_off, attrs, b"\0\0\0\0", data, self._next_order)
        self._next_order += 1
        self.refs[rtype].append(ref)
        return ref

    def remove(self, rtype: bytes, rid: int) -> None:
        ref = self.find(rtype, rid)
        if ref is None:
            raise KeyError((rtype, rid))
        self.refs[rtype].remove(ref)
        if not self.refs[rtype]:
            del self.refs[rtype]
            self.types.remove(rtype)

    def name_of(self, ref: Ref) -> str:
        if ref.name_off == 0xFFFF:
            return ""
        start = ref.name_off
        ln = self.nameblob[start]
        return _unpascal(self.nameblob[start + 1:start + 1 + ln])

    def summary(self) -> List[Tuple[bytes, int]]:
        return [(t, len(self.refs[t])) for t in self.types]

    # ----------------------------------------------------------------- write
    def to_bytes(self) -> bytes:
        out = bytearray(self.preamble[:self.data_off])
        if len(out) < self.data_off:  # new file
            out.extend(b"\0" * (self.data_off - len(out)))

        offsets: Dict[Tuple[bytes, int], int] = {}
        ordered = sorted(
            ((t, ref) for t in self.types for ref in self.refs[t]),
            key=lambda pair: pair[1].data_order,
        )
        for t, ref in ordered:
            offsets[(t, ref.id)] = len(out) - self.data_off
            out += struct.pack(">I", len(ref.data))
            out += ref.data
        data_len = len(out) - self.data_off

        # Type list + reference lists.
        tl = bytearray(struct.pack(">H", len(self.types) - 1))
        reflists = bytearray()
        base = 2 + 8 * len(self.types)
        for t in self.types:
            refs = self.refs[t]
            tl += t + struct.pack(">HH", len(refs) - 1, base + len(reflists))
            for ref in refs:
                reflists += struct.pack(">hH", ref.id, ref.name_off)
                reflists += bytes([ref.attrs])
                reflists += offsets[(t, ref.id)].to_bytes(3, "big")
                reflists += ref.handle[:4].ljust(4, b"\0")
        tl += reflists

        # Resource map: header copy, next map/file ref/attrs, offsets, lists.
        map_len = 28 + len(tl) + len(self.nameblob)
        header = struct.pack(">IIII", self.data_off, self.data_off + data_len,
                             data_len, map_len)
        # Apple's files store a zeroed header copy; ShapeShifter's embedded
        # resource files store a real copy.  Preserve whichever style was read.
        rmap = bytearray(b"\0" * 16 if self._zero_map_header else header)
        rmap += self.map_mid[:8].ljust(8, b"\0")
        rmap += struct.pack(">HH", 28, 28 + len(tl))
        rmap += tl
        rmap += self.nameblob
        assert len(rmap) == map_len

        out += rmap
        struct.pack_into(">IIII", out, 0, self.data_off,
                         self.data_off + data_len, data_len, map_len)
        return bytes(out)


__all__ = ["Rsrc", "Ref", "ResourceError"]
