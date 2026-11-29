#!/usr/bin/env python3
"""Draws moving color bars + a bouncing box into a SPLITTER screen (proof test)."""
import json, mmap, os, sys, time
import numpy as np
n = sys.argv[1] if len(sys.argv) > 1 else "1"
meta = json.load(open(f"/dev/shm/splitter-{n}.json"))
w, h, stride = meta["width"], meta["height"], meta["stride"]
fd = os.open(meta["path"], os.O_RDWR)
scr = np.frombuffer(mmap.mmap(fd, stride * h), np.uint16).reshape(h, stride // 2)[:, :w]
def c565(r, g, b): return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
bars = [c565(*c) for c in [(192,192,192),(192,192,0),(0,192,192),(0,192,0),(192,0,192),(192,0,0),(0,0,192)]]
frame = np.zeros((h, w), np.uint16)
for i, c in enumerate(bars):
    frame[:, i * w // 7:(i + 1) * w // 7] = c
t0 = time.time()
while time.time() - t0 < float(sys.argv[2] if len(sys.argv) > 2 else 170):
    f = frame.copy()
    t = time.time() - t0
    x = int((w - 80) * (0.5 + 0.5 * np.sin(t * 1.3))); y = int((h - 80) * (0.5 + 0.5 * np.sin(t * 0.9)))
    f[y:y + 80, x:x + 80] = c565(255, 255, 255)
    f[h // 2 - 1:h // 2 + 1, :] = 0; f[:, w // 2 - 1:w // 2 + 1] = 0   # center cross
    scr[:] = f
    time.sleep(1 / 30)
