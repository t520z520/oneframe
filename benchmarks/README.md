# Weston comparison

The runner starts each application on a fresh private display, waits for startup, then requests one 800 × 600 PNG per second from each compositor. It tests a real Weston server using its headless Pixman backend and kiosk shell. Only the benchmark display enables Weston's debug capture protocol. Run trusted applications only.

## Run on Debian 13

Install the main build dependencies listed in the [build guide](../docs/build.md#debian-13-without-nix), then install these additional packages.

```sh
apt-get install -y libweston-14-dev foot fonts-dejavu-mono yad glmark2-wayland \
    libgl1-mesa-dri libegl-mesa0 mesa-utils xkb-data
make all build/seat.so
python3 -m benchmarks.compare --out build/local
python3 -m benchmarks.report build/local/raw.jsonl
```

For WSL2 hardware counters, run the following in a quiet VM with Windows interop enabled. The native run needs no Docker or WSLg desktop. Set the adapter substring for your own machine. Confirm the GL renderer in each log. If it says llvmpipe the workload uses software rendering.

```sh
GALLIUM_DRIVER=d3d12 MESA_D3D12_DEFAULT_ADAPTER_NAME="RX 9070" \
    python3 -m benchmarks.compare --wsl-gpu --out build/wsl
python3 -m benchmarks.report build/wsl/raw.jsonl
```

The optional sampler needs one visible Windows VM worker and the English GPU Engine counter names. With multiple workers or unsupported counters omit the flag. The script records no GPU figure for the software apps. Each run replaces raw.jsonl in the chosen directory. Logs and a final screenshot per trial are left there for inspection. Use `--cases scroll progress` to skip GL, or change `--seconds` and `--repeats`.

## Workloads

- **idle** runs Foot with a sleeping child. This tests static screenshot overhead.
- **scroll** runs Foot with a Python producer writing ten lines approximately every 16.7 ms. The child keeps running between frames.
- **progress** animates a GTK progress bar with YAD in pulsating mode. A moving bar can return to a previous position.
- **fifo** runs glmark2's terrain benchmark with synchronized swaps. It is a synthetic workload.
- **immediate** requests unsynchronized swaps in the same scene. This tests whether clients can run ahead of the compositor.

Foot needs a seat. The small [Weston 14 module](seat.c) adds an empty seat to match One Frame. It depends on Weston's version-specific ABI and supplies no input. The system Weston installation is unchanged.

## Measurements

Three trials per backend and case. Each trial starts a fresh server and application, warms up for one second, does a preliminary capture and pauses 400 ms. One Frame also releases six callback batches for startup. During each five-second measurement captures are scheduled at 0.5, 1.5, 2.5, 3.5 and 4.5 seconds. The starting backend alternates by trial. Weston runs at its own headless cadence. There is no assumption of a fixed 60 Hz.

**CPU** is Linux process time as a percentage of one logical CPU. The runner reads user and system ticks from `/proc` for the live client tree and compositor, and adds controller CPU plus reaped child time including weston-screenshooter. The client column isolates the application and its live children. Sampling resolution on this host was 10 ms, or 0.2 percentage points per five-second run. A displayed zero may be below resolution. Windows driver and VM worker CPU are excluded.

**VM 3D** uses deltas of [Timer100Ns](https://learn.microsoft.com/en-us/dotnet/api/system.diagnostics.performancecountertype) counters from the Windows GPU Engine category for the VM worker. Each rate is 100 × busy time divided by measured wall time for the same engine. The busiest 3D engine is reported. Missing, changed or reset counters yield no estimate. Other WSL GPU work can contaminate this metric. It does not measure power, video engines, memory bandwidth or a specific Linux PID.

**Capture latency** ends when PNG bytes are in Python memory. Each Weston request launches weston-screenshooter and reads a temporary file. One Frame uses a persistent pipe, fast PNG compression and a cache. Total CPU and latency therefore describe these two end-to-end paths. Use the client column to judge changes to application work. Compare PNG sizes if transmitting over a network.

**Distinct** counts unique PNG hashes within one run. This checks for repeated bytes. It cannot establish that the most recent application state was captured. No agent decisions or task accuracy were evaluated.

## WSL2 results

Ryzen 5 9600X, Radeon RX 9070 XT, Mesa 25.0.7 D3D12, wlroots 0.18.2, Weston 14.0.2, Foot 1.21.0, YAD 0.40.0, glmark2 2023.01. The host ran Arch Linux under WSL2 with Debian 13 packages extracted into a local sysroot. No physical display was attached to the sessions.

CPU and VM 3D are medians across the three trials. Capture latency and PNG size are medians across all 15 observations. Minimum distinct counts are out of five per trial. [Raw records](wsl2.jsonl) can be checked with `python3 -m benchmarks.report benchmarks/wsl2.jsonl`.

| Case | Backend | Runs | CPU % | Client % | VM 3D % | Capture ms | PNG KiB | Min distinct |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| fifo | weston | 3 | 17.23 | 4.20 | 1.069 | 164.71 | 663.8 | 5 |
| fifo | oneframe | 3 | 3.62 | 0.20 | 0.027 | 36.21 | 1145.1 | 5 |
| scroll | weston | 3 | 6.04 | 3.60 | — | 32.24 | 33.7 | 5 |
| scroll | oneframe | 3 | 1.03 | 0.80 | — | 3.89 | 43.8 | 5 |
| progress | weston | 3 | 9.53 | 6.40 | — | 32.16 | 3.4 | 4 |
| progress | oneframe | 3 | 0.24 | 0.00 | — | 4.41 | 12.4 | 5 |
| idle | weston | 3 | 1.34 | 0.00 | — | 32.22 | 2.8 | 1 |
| idle | oneframe | 3 | 0.03 | 0.00 | — | 0.23 | 11.6 | 1 |
| immediate | weston | 3 | 63.94 | 48.00 | 18.413 | 164.84 | 663.3 | 5 |
| immediate | oneframe | 3 | 52.54 | 45.60 | 17.785 | 32.44 | 1118.9 | 5 |

Foot and the GTK dialog used less application CPU when paced. The idle terminal already used little CPU on either backend, so the end-to-end difference there reflects screenshot handling. GPU utilization fell substantially with synchronized swaps. Immediate swaps kept the 3D engine busy. The test GPU is a desktop card. These short measurements cannot predict capacity or energy savings on a low-end server.

## Single-core VPS

Ubuntu 24.04 x86_64, one vCPU, 961 MiB visible RAM. Both compositors used Pixman with Foot 1.25.0 and DejaVu Sans Mono. A temporary unprivileged service ran the locally built binaries with a 280 MiB memory limit. The limit describes the test setup, not measured memory usage. No GPU counters were collected.

To repeat the workload in the Nix development shell, run from the project root.

```sh
nix develop
make -B all build/seat.so
python3 -m benchmarks.compare --cases idle scroll --seconds 6 --repeats 4 --out build/vps
python3 -m benchmarks.report build/vps/raw.jsonl
```

[Raw measurements](vps.jsonl) cover four alternating pairs per case, one 800 × 600 PNG per second. CPU is the median percentage of one core across runs. Capture times are medians across requests.

| Case | Backend | Runs | CPU % | Client % | VM 3D % | Capture ms | PNG KiB | Min distinct |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| idle | weston | 4 | 3.24 | 0.00 | — | 66.19 | 2.8 | 1 |
| idle | oneframe | 4 | 0.05 | 0.00 | — | 0.18 | 11.6 | 1 |
| scroll | weston | 4 | 16.23 | 8.42 | — | 66.03 | 34.0 | 6 |
| scroll | oneframe | 4 | 2.52 | 1.67 | — | 9.91 | 44.4 | 6 |

Scrolling reduced total CPU by about 84% and Foot plus its producer used about 80% less CPU. Each scrolling run returned six different PNGs. Both idle clients consumed negligible CPU. The idle gap reflects the capture path, including a new weston-screenshooter process per request and One Frame's PNG cache. These results cover a terminal workload and do not estimate browser or full agent savings.

## EGL interval override on One Frame

This experiment holds the compositor and application flags constant. Each run starts a private 800 × 600 One Frame display and glmark2-wayland with `--swap-mode immediate -b terrain:duration=600`. The controller observes once a second. Only the test process and its children get a modified library search path.

- **stock** runs glmark2 with its normal EGL library.
- **forced** forwards the application's interval 0 request to the EGL driver as 1.
- **passthrough** loads the same proxy and forwards 0 unchanged. This one extra control checks the library path before the paired trials.

glmark2 2023.01 looks up the function on an explicit library handle. The [proxy](../runtime/egl/interval.c) has the filename libEGL.so and depends on the system libEGL.so.1. The runner checks the requested value, argument forwarded and EGL return code. A client opening libEGL.so.1 directly, using a different loader or using Vulkan may bypass it. The original experiment was opt-in. The native launcher now enables pacing by default (see the integrated runtime results below).

The Linux build requires EGL development headers, GNU-compatible dynamic linking and glmark2-wayland. On WSL2 the hardware sample requires a working Mesa D3D12 backend and Windows interop. From the repository root with a working compositor build and dependencies on PATH:

```sh
make all
python3 -m benchmarks.egl_interval --wsl-gpu --seconds 6 --repeats 4
```

Without `--wsl-gpu`, the runner records CPU and buffer metrics with a null GPU field. It rejects duplicate PNGs, a missing override on the instrumented path, renderer changes and unavailable hardware counters when requested. Each session warms up for one second, steps six times, takes a preliminary screenshot and waits 400 ms before sampling. The order alternates across four pairs. [Raw records](egl-interval-wsl2.jsonl) include PNG hashes and Windows counter deltas.

WSL2 x86-64, Radeon RX 9070 XT, Mesa 25.0.7 D3D12, glmark2 2023.01 and the One Frame Nix compositor built from 56279eb. CPU includes the client, compositor and controller. Counts and utilization are medians across four runs per mode. Latencies are medians across 24 captures per mode.

| Mode | VM 3D % | CPU % of one core | Buffer commits / 6 s | Callbacks / 6 s | Capture ms | Distinct images per run |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Stock immediate | 23.884 | 50.42 | 4327.5 | 0 | 32.98 | 6 |
| Forced interval 1 | 0.0359 | 3.78 | 6 | 6 | 37.70 | 6 |

The passthrough control recorded 22.87% VM 3D and 4186 commits in six seconds. Forced interval 1 reduced the measured busy fraction by 99.85% relative to stock in this scene. The VM counter covers the busiest 3D engine across WSL. It cannot establish process-specific GPU time, electricity saved or behavior on other drivers. Each forced run delivered a new buffer during each observation. The stock client submitted independently with no pending callbacks, so the step update flag was false even though PNGs changed.

## Vulkan on WSL2 with the Mesa FIFO override

[Runner](vulkan.py) · [Raw records](vulkan-wsl2.jsonl)

Both groups ran `vkcube --wsi wayland --width 800 --height 600 --present_mode 1` on a private One Frame compositor. Mode 1 requests MAILBOX. The tested display rejected IMMEDIATE (0). The only change for the forced group was [MESA_VK_WSI_PRESENT_MODE=fifo](https://docs.mesa3d.org/envvars.html#envvar-MESA_VK_WSI_PRESENT_MODE) in the client environment. No custom Vulkan layer was active in the timing runs.

The client was Debian vulkan-tools 1.4.304.0 with Mesa Dozen 26.3.1-3 on Direct3D12 (Radeon RX 9070 XT). Dozen reported itself as a non-conformant implementation for testing. The compositor came from the Nix build at 56279eb. Each run warmed up with eight steps and a preliminary observation. After 500 ms it measured two seconds without requests, followed by six seconds at one observation per second. Four pairs ran in alternating order.

| Mode | VM 3D without requests | VM 3D at 1 Hz | CPU at 1 Hz | Commits per 6 s | Median PNG time |
| --- | ---: | ---: | ---: | ---: | ---: |
| MAILBOX | 22.61% | 22.18% | 51.63% | 12104.5 | 3.11 ms |
| Forced FIFO | 0.00% | 0.0124% | 0.47% | 6 | 3.42 ms |

Medians are across four runs per mode, or 24 observations per mode for latency. The busiest WSL VM 3D engine's measured busy fraction fell by 99.94% relative to MAILBOX. CPU includes the application, compositor and controller. Zero means no counted activity in the interval. These are short measurements of a single scene and driver, with no power or process-specific GPU measurements.

Each trace pair is the number of Wayland buffer commits since the sampling window began, immediately before and after an observation. All four forced traces were [[0,1],[1,2],[2,3],[3,4],[4,5],[5,6]]. There were zero commits in each forced two-second idle window. All runs produced six distinct PNGs. A separate diagnostic layer counted vkcube queue submissions and presentation calls after warm-up. Across six irregular pauses of 0.3 to 2.1 seconds, neither count advanced during the pauses. Each observation advanced both by one. The swapchain can queue work ahead of time, so these counts do not guarantee that a captured image reflects the most recent input.

With vkcube on PATH, a built One Frame compositor and a working Mesa Wayland Vulkan ICD, the timed test runs from the repository root:

```sh
python3 -m benchmarks.vulkan --wsl-gpu --repeats 4 --seconds 6
```

Without Windows interop or a D3D12 adapter, omit `--wsl-gpu` for CPU and commit metrics only. The runner does not set a global environment variable or enable this override in normal desktop sessions.

## Integrated native runtime

The earlier two series predate the runtime defaults. The current runners launch the stock group with `Display(pacing=False)` and the forced group through the default client environment. The earlier WSL2 schedules, clients and hardware were reused. The comparison and Chromium harnesses for the older Weston series leave client overrides disabled. Some build and test activity overlapped this run, and the VM counter includes other processes.

| Application | 3D engine, stock → paced | CPU, stock → paced | Buffer commits per six seconds | Median PNG time |
| --- | --- | --- | --- | --- |
| [glmark2](egl-runtime.jsonl) | 23.153% → 0.0356% | 49.75% → 3.65% | 4118.5 → 6 | 32.62 → 35.99 ms |
| [vkcube](mesa-runtime.jsonl) | 22.552% → 0.0125% | 50.97% → 0.38% | 11559 → 6 | 3.14 → 3.46 ms |

Each paced run returned six different PNGs. The four vkcube traces had no commits in the initial two-second idle windows. The EGL passthrough control recorded 23.60% VM 3D. The graphics overrides operate together on normal native sessions. These tests use separate applications to exercise each path.
