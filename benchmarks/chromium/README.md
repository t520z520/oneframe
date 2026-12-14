# Chromium display comparison

This benchmark measures the cost of asking the same build of Chromium for one page screenshot per second. It runs locally on generated test pages. The comparison targets browser automation through CDP. Full desktop capture through One Frame's Pixman API has a different cost.

## Native Wayland on WSL2

[Raw trials](native.jsonl) cover Chromium 159.0.8154.58 with GPU acceleration disabled, Weston 16 headless with Pixman, and One Frame with and without a connected WayVNC viewer. Three rotating rounds of six seconds per case produced 108 verified PNGs at one per second. CPU is the median percentage of one logical core. Latency is the median across 18 captures per cell.

| Page | Weston CPU | One Frame CPU | One Frame + preview CPU | Weston PNG | One Frame PNG | With preview PNG |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Animated Canvas | 17.76% | 3.09% | 12.93% | 61.7 ms | 92.5 ms | 149.1 ms |
| Static dashboard | 3.92% | 2.26% | 2.09% | 37.6 ms | 122.2 ms | 122.8 ms |

Animation callbacks fell from 60/s to 5.5/s between observations, with six distinct PNGs per trial. Continuous preview drove 31 callbacks/s and received 180 raw RFB updates in each six-second animation trial. The static page needed no further viewer updates after warm-up. Small differences between static trials may reflect noise.

The preview column includes the WayVNC server and excludes the receiving client. Weston had no viewer. These runs measure the display and Chromium workload, excluding the agent, gateway, dashboard and model. They do not measure total deployment cost or compare two streaming servers. Other local tests ran during some trials. Repeat on a quiet target host before sizing a VPS.

Use the project's development environment with Chromium on PATH and a regular user with sandbox support.

```sh
make all build/seat.so
python3 -m benchmarks.chromium.run --out build/native --seconds 6 --repeats 3 --backends weston oneframe preview --cases cpu2d idle
python3 -m benchmarks.chromium.report build/native/raw.jsonl
```

## Reproduce

From the repository root, build One Frame following the main README and install Chromium and Xvfb. On Debian the additional packages are `chromium xvfb fonts-dejavu-core`. Use a regular user with a working Chromium sandbox.

```sh
make
python3 -m benchmarks.chromium.run --out build/chrome
python3 -m benchmarks.chromium.report build/chrome/raw.jsonl
```

Set `CHROME` to an executable path to choose the exact browser build. Add `--wsl-gpu` on a WSL2 machine with Windows interop and one visible VM worker. This uses the shared [GPU counter reader](../gpu.ps1). Without it the hardware usage column is empty. Optional arguments include `--seconds 5 --repeats 3 --cases webgl canvas idle cpu2d`. Each invocation replaces the selected output directory's raw.jsonl. Logs and one final PNG per trial stay in that directory.

## Method

The runner uses fresh profiles, anonymous CDP pipes, local generated content and a fixed visible 800 × 600 viewport at scale 1. The Wayland and X11 servers each have a 1024 × 768 output. The backends rotate order each round. Each run has two warm-up screenshots, followed by five measurement seconds with PNG requests at 0.5, 1.5, 2.5, 3.5 and 4.5 seconds.

- **oneframe** launches Chromium with `--ozone-platform=wayland` on a private One Frame socket. It calls `Display.step(0.1)` before each CDP capture. The latency column includes that wait.
- **xvfb** launches Chromium with `--ozone-platform=x11` on a private Xvfb display with a 24-bit screen and TCP disabled.
- **headless** uses `--headless=new` with both DISPLAY and WAYLAND_DISPLAY unset. No frame control flags are used.
- All three use `Page.captureScreenshot` with PNG and `fromSurface=true`. No desktop screenshot cache is involved. The controller checks PNG dimensions and the top-left pixel of a frame counter marker and records SHA-256 distinct counts. This detects a completely frozen animation. It cannot certify application state or pixel equality.

The static case paints the dashboard once. Canvas redraws 720 bars using requestAnimationFrame. The cpu2d case repeats the same workload with `--disable-gpu` on every backend. WebGL shades the full viewport using a time-dependent fragment shader. The pages exercise repaint scheduling, not real agent task completion.

## Interpretation

- **CPU** totals Linux process time for Chromium and its live descendants, the matching display server and Python controller. Browser CPU is shown separately. 100% corresponds to one logical core. Linux process tick granularity and worker churn introduce noise. Windows driver and hypervisor CPU are outside this measure.
- **VM 3D** is the busiest WSL VM 3D engine's busy-time fraction. It can include unrelated work. It excludes other engines, memory use and power. The [counter methodology](../README.md) explains the Timer100Ns readings. A dash means no attributed hardware result, including software renderers. A reading of 0.000 is below the displayed precision or zero on the measured engine.
- **PNG ms** includes the optional callback step, CDP round trip, encoding, transport and base64 decoding. **rAF/s** counts the page's animation callbacks per second, independently of screenshot count. The number of callbacks per observation depends on Chromium. A callback batch cannot enforce exactly one render.
- CPU, 3D and callback rates are per-trial medians. Latency is the median of all observations. Min distinct is the lowest number of different PNG hashes in any trial. CPU percentages and latencies are specific to these settings.

## WSL2 setup

Arch Linux on WSL2, Ryzen 5 9600X, Radeon RX 9070 XT, Mesa 25.0.7 with D3D12, Debian Chromium 156.0.8078.79, Xvfb 21.1.16 and wlroots 0.18.2. The local packages were extracted under a temporary sysroot. The Xvfb copy used its local xkbcomp helper directory instead of /usr/bin. Linux abstract X sockets avoided modifying WSLg's read-only socket directory. The dedicated root test environment required Chromium's sandbox to be off. Only the bundled synthetic pages ran, with temporary profiles and external name resolution blocked.

The browser reported D3D12 with OpenGL ES readback and software compositing on One Frame, D3D12 with OpenGL and accelerated compositing on Xvfb, and SwiftShader on native headless. These differences affect CPU time. The cpu2d control helps separate software drawing from the WebGL renderer choice. No weak GPU was tested.
## Recorded results

Run `python3 -m benchmarks.chromium.report benchmarks/chromium/wsl2.jsonl` to reproduce this table from the [main series](wsl2.jsonl).

| Case | Backend | CPU % | Browser % | VM 3D % | PNG ms | rAF/s | Min distinct |
|---|---|---:|---:|---:|---:|---:|---:|
| webgl | oneframe | 11.61 | 11.40 | 0.070 | 185.8 | 5.4 | 5 |
| webgl | xvfb | 27.83 | 26.80 | 1.323 | 128.3 | 60.0 | 5 |
| webgl | headless | 282.03 | 281.79 | — | 144.7 | 60.0 | 5 |
| canvas | oneframe | 3.09 | 3.00 | 0.000 | 92.0 | 5.6 | 5 |
| canvas | xvfb | 20.08 | 19.00 | 1.203 | 61.1 | 60.2 | 5 |
| canvas | headless | 11.08 | 11.00 | — | 44.7 | 60.2 | 5 |
| idle | oneframe | 2.28 | 2.20 | 0.000 | 126.3 | 0.0 | 1 |
| idle | xvfb | 2.29 | 2.20 | 0.051 | 27.0 | 0.0 | 1 |
| idle | headless | 2.08 | 2.00 | — | 11.4 | 0.0 | 1 |
| cpu2d | oneframe | 2.89 | 2.80 | — | 91.7 | 5.2 | 5 |
| cpu2d | xvfb | 12.27 | 11.60 | — | 45.5 | 60.2 | 5 |
| cpu2d | headless | 10.88 | 10.80 | — | 44.6 | 60.2 | 5 |

### Supplementary GLX control

This separate test gives a headless browser a private Xvfb DISPLAY for GLX, using `--headless=new --enable-gpu --use-angle=gl`. It includes Xvfb CPU. Run with `--cases webgl --backends headless-glx --out build/glx`. See [control records](headless-glx.jsonl). This configuration requires a display service and should be kept separate from standalone headless results.

| Case | Backend | CPU % | Browser % | VM 3D % | PNG ms | rAF/s | Min distinct |
|---|---|---:|---:|---:|---:|---:|---:|
| webgl | headless-glx | 23.20 | 23.00 | 1.230 | 145.4 | 60.2 | 5 |
