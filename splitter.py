#!/usr/bin/env python3
"""SPLITTER -- one Pi 5, two HDMI ports, two different pictures.

On the Pi 5 (vc4-kms-v3d) there is only one framebuffer, /dev/fb0, and the
kernel mirrors it onto both HDMI ports. Every fleet app draws by writing
straight into fb0, so both ports always showed the same thing.

SPLITTER takes over the display (DRM master) and drives each port itself:

  HDMI0 (HDMI-A-1)  <- a copy of /dev/fb0, at the port's current mode.
                       Apps on port 0 keep writing fb0 exactly as before.
  HDMI1 (HDMI-A-2)  <- /dev/shm/splitter-1.fb, a 720x480 RGB565 screen any
                       app can mmap and draw into like a framebuffer. Its
                       geometry is in /dev/shm/splitter-1.json.

When SPLITTER exits, the kernel gives the display back to fb0 (mirrored on
both ports again), so stopping it is always a safe way back.

Usage: sudo splitter.py [--port1-mode 720x480] [--fps 30]
"""
import argparse, fcntl, json, mmap, os, signal, sys, time
from pathlib import Path

import numpy as np
import pykms

VERSION = "0.3"
SHM = Path("/dev/shm")
FMT = "RG16"     # RGB565, same as fb0 on HIDEF/QUAD
DRM_IOCTL_SET_MASTER = 0x641E   # _IO('d', 0x1e)
CHECK_SEC = 0.5                 # how often to make sure we still own both ports


def pick_mode(conn, spec):
    """spec 'WxH' or 'WxHi'; prefers ~60 Hz."""
    want_i = spec.endswith("i")
    w, h = (int(v) for v in spec.rstrip("i").split("x"))
    best = None
    for m in conn.get_modes():
        if m.hdisplay == w and m.vdisplay == h and bool(m.flags & 0x10) == want_i:
            if best is None or abs(m.vrefresh - 60) < abs(best.vrefresh - 60):
                best = m
    if best is None:
        raise SystemExit(f"{conn.fullname}: no {spec} mode")
    return best


class Output:
    def __init__(self, card, res, name, mode):
        self.conn = res.reserve_connector(name)
        self.crtc = res.reserve_crtc(self.conn)
        self.plane = res.reserve_primary_plane(self.crtc, pykms.PixelFormat.RGB565)
        self.mode = mode
        self.w, self.h = mode.hdisplay, mode.vdisplay
        self.fbs = [pykms.DumbFramebuffer(card, self.w, self.h, FMT) for _ in range(2)]
        self.views = [np.frombuffer(fb.map(0), np.uint8).reshape(self.h, fb.stride(0)) for fb in self.fbs]
        self.cur = 0
        for v in self.views:
            v[:] = 0

    def back(self):
        return self.views[1 - self.cur]

    def swap(self):
        self.cur = 1 - self.cur
        return self.fbs[self.cur]


def open_fb0():
    sysd = Path("/sys/class/graphics/fb0")
    w, h = (int(v) for v in (sysd / "virtual_size").read_text().split(","))
    stride = int((sysd / "stride").read_text())
    fd = os.open("/dev/fb0", os.O_RDONLY)
    mm = mmap.mmap(fd, stride * h, mmap.MAP_SHARED, mmap.PROT_READ)
    return np.frombuffer(mm, np.uint8).reshape(h, stride), w, h


def open_shm_screen(n, w, h):
    stride = w * 2
    path = SHM / f"splitter-{n}.fb"
    size = stride * h
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o664)
    if os.fstat(fd).st_size != size:
        os.ftruncate(fd, size)
    try:
        os.fchown(fd, -1, 44)            # group video, like /dev/fb0
        os.fchmod(fd, 0o664)
    except OSError:
        pass
    mm = mmap.mmap(fd, size, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)
    meta = SHM / f"splitter-{n}.json"
    meta.write_text(json.dumps(dict(path=str(path), width=w, height=h, bpp=16, stride=stride, format="RGB565")))
    try:
        os.chown(meta, -1, 44)
    except OSError:
        pass
    return np.frombuffer(mm, np.uint8).reshape(h, stride)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port1-mode", default="720x480")
    ap.add_argument("--fps", type=float, default=30)
    a = ap.parse_args()

    card = pykms.Card()
    res = pykms.ResourceManager(card)
    c0 = next(c for c in card.connectors if c.fullname == "HDMI-A-1")
    c1 = next(c for c in card.connectors if c.fullname == "HDMI-A-2")
    fb0, fw, fh = open_fb0()
    # port 0: same size as fb0 (its current mode -- 1080i on HIDEF)
    m0 = None
    for spec in (f"{fw}x{fh}i", f"{fw}x{fh}"):
        try:
            m0 = pick_mode(c0, spec); break
        except SystemExit:
            pass
    m1 = pick_mode(c1, a.port1_mode)
    outs = [Output(card, res, "HDMI-A-1", m0), Output(card, res, "HDMI-A-2", m1)]
    scr1 = open_shm_screen(1, outs[1].w, outs[1].h)
    print(f"SPLITTER: HDMI0 {m0.name}@{m0.vrefresh} <- /dev/fb0 {fw}x{fh}; "
          f"HDMI1 {m1.name}@{m1.vrefresh} <- {SHM}/splitter-1.fb", flush=True)

    def take_over(why):
        """(Re)claim DRM master and put both ports on our own CRTCs. Run at
        start and whenever we lose them: a VT switch (STRINGS launching the
        next HDMI0 app with `openvt -s`) drops our master and the kernel
        puts its mirrored fb0 back on both ports (2026-11-28)."""
        try:
            fcntl.ioctl(card.fd, DRM_IOCTL_SET_MASTER)
        except OSError as e:
            print(f"SPLITTER: set master failed ({e}), retrying", flush=True)
            return False
        req = pykms.AtomicReq(card)
        for o in outs:
            if not hasattr(o, "blob"):
                o.blob = o.mode.to_blob(card)
            req.add(o.conn, "CRTC_ID", o.crtc.id)
            req.add(o.crtc, {"ACTIVE": 1, "MODE_ID": o.blob.id})
            req.add_plane(o.plane, o.fbs[o.cur], o.crtc)
        r = req.commit_sync(allow_modeset=True)
        print(f"SPLITTER: took the display ({why}), modeset {'ok' if not r else r}", flush=True)
        return not r

    def still_ours():
        """Each port still on our CRTC, and each CRTC still running OUR mode
        (2026-11-28: the kernel's fbdev restore can put its own mode -- 1280x720
        on the converter -- back on the same CRTC, leaving our 720x480 plane
        in its top-left corner)."""
        for o in outs:
            o.conn.refresh_props()
            o.crtc.refresh_props()
            if o.conn.get_prop_value("CRTC_ID") != o.crtc.id:
                return False
            if o.crtc.get_prop_value("MODE_ID") != o.blob.id or not o.crtc.get_prop_value("ACTIVE"):
                return False
        return True

    take_over("start")

    running = [True]
    signal.signal(signal.SIGTERM, lambda *_: running.__setitem__(0, False))
    signal.signal(signal.SIGINT, lambda *_: running.__setitem__(0, False))
    period = 1.0 / a.fps
    n, t_stat, busy = 0, time.monotonic(), 0.0
    w0b, w1b = min(fw, outs[0].w) * 2, outs[1].w * 2
    hh0 = min(fh, outs[0].h)
    last_check = 0.0
    while running[0]:
        if time.monotonic() - last_check > CHECK_SEC:
            last_check = time.monotonic()
            if not still_ours():
                if not take_over("lost a port"):
                    time.sleep(1)
                    continue
        t0 = time.monotonic()
        outs[0].back()[:hh0, :w0b] = fb0[:hh0, :w0b]
        outs[1].back()[:, :w1b] = scr1[:, :w1b]
        req = pykms.AtomicReq(card)
        for o in outs:
            req.add_plane(o.plane, o.swap(), o.crtc)
        r = req.commit_sync()
        if r:
            take_over(f"frame commit failed {r}")
        busy += time.monotonic() - t0
        n += 1
        if time.monotonic() - t_stat > 60:
            print(f"SPLITTER: {n / (time.monotonic() - t_stat):.1f} fps, "
                  f"{1000 * busy / n:.1f} ms/frame incl. vblank wait", flush=True)
            n, t_stat, busy = 0, time.monotonic(), 0.0
        left = period - (time.monotonic() - t0)
        if left > 0:
            time.sleep(left)
    print("SPLITTER: stopping, display goes back to fb0", flush=True)


if __name__ == "__main__":
    main()
