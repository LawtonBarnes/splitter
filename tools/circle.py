#!/usr/bin/env python3
"""Geometry test for a SPLITTER screen: a big circle, a grid of squares, a
center cross and corner circles, drawn for a 4:3 display. 720x480 shown at
4:3 has pixels 8/9 as wide as tall, so circles are drawn 9/8 wider in pixels.
If the circle looks round and the grid cells square, nothing is squeezed.
Writes the screen once and exits (SPLITTER keeps showing it)."""
import json, mmap, os, sys

import numpy as np

n = sys.argv[1] if len(sys.argv) > 1 else "1"
meta = json.load(open(f"/dev/shm/splitter-{n}.json"))
w, h, stride = meta["width"], meta["height"], meta["stride"]
fd = os.open(meta["path"], os.O_RDWR)
scr = np.frombuffer(mmap.mmap(fd, stride * h), np.uint16).reshape(h, stride // 2)[:, :w]

par = (4 / 3) / (w / h)            # pixel aspect (width/height) on a 4:3 tube: 8/9 for 720x480
def c565(r, g, b): return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
WHITE, GREY, BLACK, RED, YELLOW = c565(255, 255, 255), c565(90, 90, 90), 0, c565(255, 40, 40), c565(255, 220, 0)

yy, xx = np.mgrid[0:h, 0:w]
X = (xx + 0.5 - w / 2) * par        # in "display units" = vertical pixels
Y = yy + 0.5 - h / 2
img = np.full((h, w), BLACK, np.uint16)

# grid: squares 40 display-units on a side, centered
cell = 40
gx = np.abs((X % cell)) < 1.0
gy = np.abs((Y % cell)) < 1.0
img[gx | gy] = GREY

def ring(cx, cy, r, color, t=1.6):
    d = np.hypot(X - cx, Y - cy)
    img[np.abs(d - r) < t] = color

ring(0, 0, 0.45 * h, WHITE, 2.0)            # big circle, 90% of the height
ring(0, 0, 0.25 * h, YELLOW, 1.6)
half_w = (w / 2) * par
for sx in (-1, 1):                           # corner circles, near the 4:3 corners
    for sy in (-1, 1):
        ring(sx * (half_w - 0.12 * h), sy * (h / 2 - 0.12 * h), 0.09 * h, RED, 1.6)
img[(np.abs(X) < 1.0) | (np.abs(Y) < 1.0)] = WHITE   # center cross
img[:2, :] = img[-2:, :] = WHITE                       # frame edge (overscan check)
img[:, :2] = img[:, -2:] = WHITE
scr[:] = img
print(f"circle drawn on screen {n}: {w}x{h}, pixel aspect {par:.3f}")
