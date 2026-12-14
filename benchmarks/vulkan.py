"""Measure Mesa's FIFO override on an otherwise unchanged Wayland vkcube."""

import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess as sp
import time

from benchmarks.compare import cpu, gpu_delta, meter
from oneframe import Display


def trial(folder, mode, index, seconds, sample):
    path = folder / f"{index}-{mode}.log"
    with ExitStack() as stack:
        display = stack.enter_context(Display(800, 600, pacing=mode == "forced"))
        log = stack.enter_context(path.open("wb"))
        env = display.env.copy()
        if mode == "stock":
            env.pop("MESA_VK_WSI_PRESENT_MODE", None)
        elif env.get("MESA_VK_WSI_PRESENT_MODE") != "fifo":
            raise RuntimeError("The runtime did not set the Mesa override")
        client = sp.Popen(
            [
                "stdbuf",
                "-oL",
                "vkcube",
                "--wsi",
                "wayland",
                "--width",
                "800",
                "--height",
                "600",
                "--present_mode",
                "1",
            ],
            env=env,
            stdin=sp.DEVNULL,
            stdout=log,
            stderr=log,
        )
        stack.callback(client.wait, timeout=3)
        stack.callback(client.kill)
        display.wait_mapped()
        for _ in range(8):
            display.step(0.1)
            time.sleep(0.025)
        display.observe()
        time.sleep(0.5)
        lines = path.read_text(errors="replace").splitlines()
        renderer = next((s for s in lines if "Selected GPU" in s), "")
        if not renderer or client.poll() is not None:
            raise RuntimeError(f"Check vkcube renderer in {path}")

        def stats():
            return (cpu(client.pid), cpu(display._server.pid), time.process_time())

        idle_start = display.stats()
        ig0 = sample()
        time.sleep(2)
        ig1 = sample()
        before = display.stats()
        g0 = sample()
        cpu0 = stats()
        start = time.monotonic()
        hashes, latency, updated = [], [], []
        trace = []
        for i in range(seconds):
            time.sleep(max(0, start + i + 0.5 - time.monotonic()))
            pre = display.stats()
            t = time.monotonic()
            data, fresh = display.observe()
            latency.append(round((time.monotonic() - t) * 1000, 3))
            post = display.stats()
            trace.append(
                [
                    pre["buffers"] - before["buffers"],
                    post["buffers"] - before["buffers"],
                ]
            )
            if (
                data[:8] != b"\x89PNG\r\n\x1a\n"
                or data[16:24] != b"\x00\x00\x03 \x00\x00\x02X"
            ):
                raise ValueError("Expected 800x600 PNG")
            updated.append(fresh)
            hashes.append(sha256(data).hexdigest())
            if i == 0:
                (folder / f"{mode}-first.png").write_bytes(data)
        time.sleep(max(0, start + seconds - time.monotonic()))
        elapsed = time.monotonic() - start
        cpu1 = stats()
        g1 = sample()
        after = display.stats()
        (folder / f"{mode}-last.png").write_bytes(data)
        if client.poll() is not None or len(set(hashes)) != seconds:
            raise RuntimeError(f"Client exited or images repeated in {path}")
        parts = [round(100 * (b - a) / elapsed, 3) for a, b in zip(cpu0, cpu1)]
        return dict(
            mode=mode,
            trial=index,
            seconds=round(elapsed, 4),
            renderer=renderer,
            idle_buffers=before["buffers"] - idle_start["buffers"],
            idle_gpu_pct=gpu_delta(ig0, ig1),
            idle_start=ig0,
            idle_end=ig1,
            gpu_pct=gpu_delta(g0, g1),
            gpu_start=g0,
            gpu_end=g1,
            cpu_pct=round(sum(parts), 3),
            client_pct=parts[0],
            server_pct=parts[1],
            controller_pct=parts[2],
            buffers=after["buffers"] - before["buffers"],
            callbacks=after["callbacks"] - before["callbacks"],
            trace=trace,
            latency_ms=latency,
            updated=updated,
            distinct=len(set(hashes)),
            sha256=hashes,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("build/vulkan-results"))
    parser.add_argument("--seconds", type=int, default=6)
    parser.add_argument("--repeats", type=int, default=4)
    parser.add_argument("--wsl-gpu", action="store_true")
    args = parser.parse_args()
    if args.seconds < 2 or args.repeats < 1:
        parser.error("Use >= 2 seconds and >= 1 round")
    args.out.mkdir(parents=True, exist_ok=True)
    rows = []
    with meter(args.wsl_gpu) as sample, (args.out / "raw.jsonl").open("w") as out:
        for i in range(args.repeats):
            modes = ["stock", "forced"]
            if i % 2:
                modes.reverse()
            for mode in modes:
                row = trial(args.out, mode, i + 1, args.seconds, sample)
                if args.wsl_gpu and (
                    row["gpu_pct"] is None
                    or "Direct3D12" not in row["renderer"]
                    or "type: Cpu" in row["renderer"]
                ):
                    raise RuntimeError("Missing WSL D3D12 hardware counter")
                rows.append(row)
                print(json.dumps(row), file=out, flush=True)
                print(
                    mode,
                    i + 1,
                    row["gpu_pct"],
                    row["idle_buffers"],
                    row["trace"],
                    flush=True,
                )
    if len({r["renderer"] for r in rows}) != 1:
        raise RuntimeError("Renderer changed")
    for mode in ["stock", "forced"]:
        group = [r for r in rows if r["mode"] == mode]
        print(
            mode,
            {
                k: median(r[k] for r in group)
                for k in ("cpu_pct", "buffers", "callbacks", "distinct", "gpu_pct")
                if group[0][k] is not None
            },
            median(t for r in group for t in r["latency_ms"]),
        )


if __name__ == "__main__":
    main()
