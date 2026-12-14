"""Measure glmark2 immediate on One Frame with a process-local EGL override."""

import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median
import subprocess as sp
import time

from benchmarks.compare import command, cpu, gpu_delta, meter
from oneframe import Display


def trial(folder, shim, mode, index, seconds, sample):
    path = folder / f"{index}-{mode}.log"
    with ExitStack() as stack:
        display = stack.enter_context(Display(800, 600, pacing=mode == "forced"))
        log = stack.enter_context(path.open("wb"))
        env = display.env.copy()
        env["ONEFRAME_EGL_TRACE"] = "1"
        if mode != "forced":
            env.pop("ONEFRAME_FORCE_INTERVAL", None)
        if mode == "passthrough":
            env["LD_LIBRARY_PATH"] = os.pathsep.join(
                [str(shim)]
                + ([env["LD_LIBRARY_PATH"]] if env.get("LD_LIBRARY_PATH") else [])
            )
        client = sp.Popen(
            command("immediate"), env=env, stdin=sp.DEVNULL, stdout=log, stderr=log
        )
        # A synchronized swap can block a client waiting for the next callback.
        stack.callback(client.wait, timeout=3)
        stack.callback(client.kill)
        time.sleep(1)
        display.wait_mapped()
        for _ in range(6):
            display.step(0.03)
        display.observe()
        time.sleep(0.4)
        lines = path.read_text(errors="replace").splitlines()
        renderer = next(
            (s.split("GL_RENDERER:")[1].strip() for s in lines if "GL_RENDERER:" in s),
            "",
        )
        calls = [s for s in lines if "OneFrame EGL" in s]
        expected = f"OneFrame EGL requested=0 applied={int(mode == 'forced')} ok=1"
        if (
            not renderer
            or (mode != "stock" and (not calls or set(calls) != {expected}))
            or (mode == "stock" and calls)
        ):
            raise RuntimeError(f"Unverified renderer or swap interval in {path}")

        def stats():
            return (cpu(client.pid), cpu(display._server.pid), time.process_time())

        before = display.stats()
        g0 = sample()
        cpu0 = stats()
        start = time.monotonic()
        hashes, latency, updated = [], [], []
        for i in range(seconds):
            time.sleep(max(0, start + i + 0.5 - time.monotonic()))
            t = time.monotonic()
            data, fresh = display.observe()
            latency.append(round((time.monotonic() - t) * 1000, 3))
            if (
                data[:8] != b"\x89PNG\r\n\x1a\n"
                or data[16:24] != b"\x00\x00\x03 \x00\x00\x02X"
            ):
                raise ValueError("Expected 800x600 PNG")
            updated.append(fresh)
            hashes.append(sha256(data).hexdigest())
        time.sleep(max(0, start + seconds - time.monotonic()))
        elapsed = time.monotonic() - start
        cpu1 = stats()
        g1 = sample()
        after = display.stats()
        if client.poll() is not None or len(set(hashes)) != seconds:
            raise RuntimeError(f"Client exited or images repeated in {path}")
        parts = [round(100 * (b - a) / elapsed, 3) for a, b in zip(cpu0, cpu1)]
        return dict(
            mode=mode,
            trial=index,
            seconds=round(elapsed, 4),
            renderer=renderer,
            interval_log=calls,
            gpu_pct=gpu_delta(g0, g1) if "D3D12" in renderer else None,
            gpu_start=g0,
            gpu_end=g1,
            cpu_pct=round(sum(parts), 3),
            client_pct=parts[0],
            server_pct=parts[1],
            controller_pct=parts[2],
            buffers=after["buffers"] - before["buffers"],
            callbacks=after["callbacks"] - before["callbacks"],
            latency_ms=latency,
            updated=updated,
            distinct=len(set(hashes)),
            sha256=hashes,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("build/egl-results"))
    parser.add_argument("--shim", type=Path, default=Path("build/egl-shim"))
    parser.add_argument("--seconds", type=int, default=6)
    parser.add_argument("--repeats", type=int, default=4)
    parser.add_argument("--wsl-gpu", action="store_true")
    args = parser.parse_args()
    if (
        args.seconds < 2
        or args.repeats < 1
        or not all(
            (args.shim / f).is_file() for f in ("libEGL.so", "liboneframe-interval.so")
        )
    ):
        parser.error("Build the shim first, use >= 2 seconds and >= 1 round")
    args.out.mkdir(parents=True, exist_ok=True)
    rows = []
    with meter(args.wsl_gpu) as sample, (args.out / "raw.jsonl").open("w") as out:
        for i in range(args.repeats):
            modes = ["stock", "forced"]
            if i % 2:
                modes.reverse()
            if i == 0:
                modes.insert(0, "passthrough")
            for mode in modes:
                row = trial(
                    args.out, args.shim.resolve(), mode, i + 1, args.seconds, sample
                )
                if args.wsl_gpu and row["gpu_pct"] is None:
                    raise RuntimeError("Missing WSL D3D12 hardware counter")
                rows.append(row)
                print(json.dumps(row), file=out, flush=True)
                print(
                    mode,
                    i + 1,
                    row["gpu_pct"],
                    row["buffers"],
                    row["distinct"],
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
