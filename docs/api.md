# Capturing a Wayland application from Python

Run `nix develop -c make -B` in the checkout, then run this example from the repository root inside `nix develop`. For a native build, follow the [build instructions](build.md).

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

- `step(timeout)` releases one batch of pending callbacks on mapped surfaces. If there are no pending callbacks, it returns immediately. Otherwise it waits for the first new buffer anywhere on this display, up to the supplied timeout in seconds. It skips composition.
- `capture()` returns a PNG without issuing callbacks. It reuses the previous PNG if no surface has committed, unmapped or been destroyed since capture.
- `observe(timeout)` calls both. A false update flag means no new buffer was detected during the wait. The PNG still shows the latest available state. The timeout covers waiting for a commit. Encoding takes additional time.
- `stats()` reports mapped surface count, pending callback count, cumulative callbacks sent, buffer commits, successful capture requests, actual PNG encodes and the scene revision. A buffer commit does not guarantee a pixel change.
- Use several steps before capturing for a frame-count-based animation. No virtual clock is supplied. Time-based animations can jump ahead after a long pause.

Each Display has a private runtime directory and one server process. The parent environment, WSLg and other sessions are untouched. Calls are synchronous. Use a single caller per Display. Closing it terminates direct clients launched by the wrapper. The private socket does not sandbox applications.

## Frame scheduling

The [server](../compositor/src/server.c) and [Python controller](../runtime/oneframe/__init__.py) communicate over private pipes. The Python controller requests composition explicitly. Wayland screen and window capture clients can also request frames. For Python observations, the C event loop waits for a new buffer or a deadline without polling the client. A changed scene gets a full Pixman redraw and fast lossless PNG encoding. Fast encoding trades larger files for less CPU time.

A step releases callbacks on **all mapped surfaces**. The first buffer commit can come from an unrelated window. Use a single trusted app per display. The update flag confirms a commit during the wait, not that a task is complete. For a clock-driven client that submits on its own, a capture may change even if the flag is false.

## Callback experiment

`benchmarks/experiment.py` runs the same unmodified `weston-simple-shm` animation in two fresh sessions. Both save the PNGs in memory at one-second intervals. The first also pulses between captures. Counts exclude startup. On WSL2 with wlroots 0.18.2 and Weston 14.0.2, one run produced

```text
60 Hz, 3.007s callbacks=180 buffers=180 captures=3 distinct_pngs=3 missed=0
1 Hz, 3.007s callbacks=3 buffers=3 captures=3 distinct_pngs=3 missed=0
```

These rates are requested by the harness. They compare two schedules on One Frame. They do not measure another compositor, energy, GPU usage, or agent accuracy. Different runs may vary. The tests also exercise `weston-simple-damage` with rotating buffer transforms, idle captures, disconnects, timeouts and concurrent displays.

## Wayland capture clients

The compositor accepts `zwlr_screencopy_manager_v1` for the whole output and, on wlroots 0.19, `ext_image_copy_capture_manager_v1` for individual toplevels. A request releases the outstanding frame callbacks. The compositor schedules a copy after 16 ms when callbacks were released, or after 1 ms otherwise. These requests do not use the Python PNG cache or its 100 ms timeout. A slow application can miss that copy.

Native windows initially overlap at the origin. Focus raises a window. Window capture draws its surface and subsurfaces even if another window covers it. Popup surfaces are separate windows. Use X11 mode for traditional decorations and window positioning.

## Client frame pacing

`Display()`, the capture CLI and `oneframe-desktop --native` enable client pacing by default. It affects processes inheriting the display's client environment. The parent shell, compositor and X11 compatibility launcher keep their existing settings. `Display(pacing=False)` or `--no-pacing` preserves inherited settings and disables the extra client overrides. The compositor still schedules Wayland callbacks on observation.

- Mesa clients inherit `MESA_VK_WSI_PRESENT_MODE=fifo`. Drivers can ignore the setting. No custom Vulkan layer is required.
- The Nix runtime or `make all` provides two small shared objects. A preload handles direct EGL symbol references. A private libEGL.so forwards explicit lookups to libEGL.so.1. The wrapper changes interval 0 to 1 and preserves other values. `ONEFRAME_EGL_TRACE=1` logs the request, forwarded interval and driver return code. Python-only installations without these files enable only the Mesa setting.
- Explicit lookups on libEGL.so.1, private loaders, a sanitized environment or a different ABI can bypass the wrapper. A synchronized swap can block a client waiting for a callback. Disable pacing for clients that stop handling input or depend on continuous rendering. The launcher cannot throttle unrelated compute queues.
