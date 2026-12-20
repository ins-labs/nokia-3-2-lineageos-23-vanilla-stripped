#!/usr/bin/env python3
# Reject mostly blank / center-only boot art. Activity identity is checked separately in the guest.
import sys
from PIL import Image

try:
    with Image.open(sys.argv[1], formats=["PNG"]) as image:
        w, h = image.size
        if not (100 <= w <= 4096 and 100 <= h <= 4096):
            raise ValueError(f"unsupported screen size: {w}x{h}")
        pixels = image.convert("L").load()
        # The tested boot art is centered. Settings text has edges in both outer bands.
        bands = [(0, h // 4), (h * 3 // 4, h)]
        counts = [sum(abs(pixels[x, y] - pixels[x + 1, y]) >= 20
                      for y in range(y0, y1) for x in range(w - 1))
                  for y0, y1 in bands]
        floors = [max(16, (w - 1) * (y1 - y0) // 2000) for y0, y1 in bands]
        print(f"top_edges={counts[0]} bottom_edges={counts[1]} min_edges={floors[0]}/{floors[1]}")
        sys.exit(0 if all(n >= floor for n, floor in zip(counts, floors)) else 1)
except (OSError, ValueError) as exc:
    print(f"invalid PNG: {exc}")
    sys.exit(1)
