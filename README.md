# Puma-on-Jaguar

Bring the Mac OS X 10.1 **Puma** Aqua appearance to Mac OS X 10.2
**Jaguar**, while keeping Jaguar's Quartz Extreme accelerated graphics.

The approach is to reuse the original Puma 10.1 system resources and
binaries (native artwork, colors, fonts, shadows) instead of repainting
anything by hand.

## Status

Early reconnaissance and reverse-engineering phase. See
[`docs/PORTING-LOG.md`](docs/PORTING-LOG.md) for the chronological record.

## Layout

- `tools/` — resource decoding/merging tools (to be populated)
- `scripts/` — build, deploy and verification helpers (VM details are
  supplied locally, never committed)
- `docs/PORTING-LOG.md` — running engineering log
