# SPLITTER

**Fleet only:** part of the McBrain fleet (needs STRINGS); a Pi 5 feature.

On a Raspberry Pi 5 the kernel has one framebuffer (`/dev/fb0`) and mirrors it onto both HDMI
ports. SPLITTER takes over the display and drives each port itself, so one Pi shows two
different pictures:

| Port | Picture | Apps |
|---|---|---|
| HDMI0 | a copy of `/dev/fb0` at the port's own mode (1080i on HIDEF) | unchanged |
| HDMI1 | `/dev/shm/splitter-1.fb`, 720x480 RGB565 (`splitter-1.json` = geometry) | opt in with `SPLITTER_SCREEN` |

Stopping SPLITTER hands the display back to the kernel (fb0 mirrored again).

HDMI1 is its own "virtual puppet": `strings-1.service` runs a second STRINGS with
`STRINGS_SCREEN=1` (port 8421, `state-1.json`, relay keyboard `strings-remote-relay-1`). It
launches an app's script under `/opt/splitter/bin/python3-s1` on tty2 with
`SPLITTER_SCREEN=/dev/shm/splitter-1.json`, `STRINGS_INPUT=strings-remote-relay-1` and HDMI1's
audio (`vc4hdmi1`). Apps that can't draw there report `not_compatible`.

Screen 0's STRINGS (drop-in `STRINGS_SPLITTER=1`) stops SPLITTER while an app that drives the
display hardware itself runs (TV DINNER, SPORTATORIUM, WX) and starts it again afterwards.

App opt-in: the app's FrameBuffer reads path/width/height/bpp/stride from the
`SPLITTER_SCREEN` JSON instead of `/sys/class/graphics/fb0`; its keyboard scan, when
`STRINGS_INPUT` is set, opens only that device and grabs it.

Install: clone to `/opt/splitter`, `./install.sh`. Needs `python3-kms++`.
Tools: `tools/testpattern.py`, `tools/circle.py` (4:3 geometry check).
