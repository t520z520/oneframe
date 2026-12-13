# One Frame

> **Your AI agent doesn't need 60 FPS.**
>
> **It needs one frame, when it asks for it.**

A request-driven headless Wayland compositor for GUI agents. Give an animated client a frame callback when you want to look, wait for a buffer, then take a PNG. The display stays alive between observations.

**Status · experimental** — Linux, wlroots 0.18, xdg-shell, shared-memory buffers, CPU composition with Pixman. Tested on WSL2 with Weston 14 clients. Use one trusted app per display. No physical display or GPU required.

## Try it

On Debian 13 (trixie), including a Debian WSL2 distro, install the build dependencies as root.

```sh
apt-get update
apt-get install -y build-essential pkg-config python3 libwlroots-0.18-dev \
    libwayland-bin wayland-protocols libpng-dev weston
```

As a regular user, run these from the checkout.

```sh
make test
python3 experiment.py
python3 oneframe.py --width 320 --height 320 --frames 3 --interval 1 -- weston-simple-shm
```

Open `frames/0001.png` through `0003.png`. The CLI overwrites matching filenames. Choose another directory with `--output`. The JSON lines report counters and whether any new buffer arrived during each observation.

With Docker, run `docker build -t oneframe .`, then `docker run --rm oneframe` for the experiment or `docker run --rm oneframe make test` for integration tests. No host Wayland socket or GPU mount is needed.

## Python API

Python 3.10+ and the standard library are sufficient after building the server.

```python
from pathlib import Path
from oneframe import Display

with Display(640, 480) as desktop:
    desktop.launch("weston-simple-shm")
    desktop.wait_mapped(timeout=5)
    png, updated = desktop.observe(timeout=0.1)
    Path("snapshot.png").write_bytes(png)
    print(updated, desktop.stats())
```

- `step(timeout)` releases one batch of pending callbacks on mapped surfaces. It waits for the first new buffer anywhere on this display, up to the supplied seconds. It skips composition.
- `capture()` composites the latest buffers into one PNG without issuing callbacks.
- `observe(timeout)` calls both. A false update flag means no new buffer was detected during the wait. The PNG still shows the latest available state. The timeout covers waiting for a commit. Encoding takes additional time.
- `stats()` reports mapped surface count, pending callback count, cumulative callbacks sent, buffer commits and successful captures. A buffer commit does not guarantee a pixel change.
- Use several steps before capturing for a frame-count-based animation. No virtual clock is supplied. Time-based animations can jump ahead after a long pause.

Each Display has a private runtime directory and one server process. The parent environment, WSLg and other sessions are untouched. Calls are synchronous. Use a single caller per Display. Closing it terminates direct clients launched by the wrapper. The private socket does not sandbox applications.

## Reproduce the comparison

`experiment.py` runs the same unmodified `weston-simple-shm` animation in two fresh sessions. Both save the PNGs in memory at one-second intervals. The first also pulses between captures. Counts exclude startup. On WSL2 with wlroots 0.18.2 and Weston 14.0.2, one run produced

```text
60 Hz, 3.007s callbacks=180 buffers=180 captures=3 distinct_pngs=3 missed=0
1 Hz, 3.007s callbacks=3 buffers=3 captures=3 distinct_pngs=3 missed=0
```

These rates are requested by the harness. They compare two schedules on One Frame. They do not measure another compositor, energy, GPU usage, or agent accuracy. Different runs may vary. The tests also exercise `weston-simple-damage` with rotating buffer transforms, idle captures, disconnects, timeouts and concurrent displays.

## How it works

The C server processes Wayland requests continuously. Its headless output can emit timing events, but no periodic handler paints the scene. The controller communicates over anonymous pipes. A single byte requests statistics (`s`), a callback pulse (`p`), composition (`c`), or shutdown (`q`). Startup and each non-shutdown command return one JSON line followed by exactly `bytes` binary bytes. Only captures include a payload. EOF also stops the server.

The scene uses wlroots xdg-shell helpers, with top-level windows stacked at the origin. A capture forces a full redraw and reads the Pixman buffer into libpng. No screenshot caching or GPU intercepts. See [server.c](src/server.c) and [oneframe.py](oneframe.py).

## Limits

- [Wayland frame callbacks](https://wayland.freedesktop.org/docs/html/apa.html#protocol-spec-wl_surface-request-frame) are pacing hints. Independent timers, GPU jobs and clients that ignore callbacks can keep running. Clients also draw an initial buffer before observation.
- Clients must connect to One Frame at launch. Another compositor's existing windows cannot be paced this way. An initial buffer is required for `wait_mapped`.
- One output, up to 4096 × 4096, little-endian Linux. No keyboard or pointer injection, XWayland, GPU DMA-BUF import, Vulkan layer or desktop window management. Apps requiring these features may fail to start.
- Native dependencies target the wlroots 0.18 API. Newer releases need a port. Use the Debian environment above when your distro has a different ABI.
