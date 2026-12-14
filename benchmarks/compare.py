"""Measure equal screenshot schedules on isolated headless Wayland displays."""
import argparse
import base64
from contextlib import contextmanager, ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
import subprocess as sp
import sys
import tempfile
import time

from oneframe import Display

ROOT = Path(__file__).resolve().parents[1]
APPS = ("idle", "scroll", "progress", "fifo", "immediate")
TICKS = os.sysconf("SC_CLK_TCK")


def command(case):
    if case in ("idle", "scroll"):
        child = ["sleep", "600"] if case == "idle" else [
            sys.executable, "-u", "-c",
            "import time,itertools\nfor i in itertools.count():\n"
            " print((str(i)+' output '*10+'\\n')*10,end='')\n time.sleep(1/60)"]
        return ["foot", "-o", "workers=1", "-f", "DejaVu Sans Mono:size=10",
                "-w", "800x600", "-o", "csd.preferred=none", *child]
    if case == "progress":
        return ["yad", "--progress", "--pulsate", "--no-buttons", "--no-escape",
                "--width=800", "--height=600", "--undecorated"]
    return ["stdbuf", "-oL", "glmark2-wayland", "--data-path",
            os.getenv("GLMARK2_DATA_PATH", "/usr/share/glmark2"),
            "--swap-mode", case, "--size", "800x600", "-b", "terrain:duration=600"]


def cpu(pid):
    # All threads of this process, plus running children such as foot's PTY producer.
    root = Path("/proc") / str(pid)
    stat = (root / "stat").read_text().rsplit(")", 1)[1].split()
    children = set()
    for path in root.glob("task/*/children"):
        children.update(path.read_text().split())
    return (int(stat[11]) + int(stat[12])) / TICKS + sum(cpu(c) for c in children)


def controller_cpu():
    # The short-lived weston-screenshooter processes have already exited.
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return time.process_time() + usage.ru_utime + usage.ru_stime


@contextmanager
def meter(enabled):
    if not enabled:
        yield lambda: {}
        return
    script = Path(__file__).with_name("gpu.ps1").read_text()
    encoded = base64.b64encode(script.encode("utf-16le")).decode()
    proc = sp.Popen(["powershell.exe", "-NoProfile", "-NonInteractive",
                     "-EncodedCommand", encoded], stdin=sp.PIPE, stdout=sp.PIPE)

    def sample():
        proc.stdin.write(b"read\n")
        proc.stdin.flush()
        return json.loads(proc.stdout.readline())

    try:
        sample()
        yield sample
    finally:
        stop(proc)


def gpu_delta(start, end):
    # Timer100Ns, measured across the same VM and engine. Never substitute zero
    # for missing counters, instance churn or a reset.
    if not start or start.keys() != end.keys():
        return None
    rates = {}
    for key, (raw, stamp) in start.items():
        delta = end[key][0] - raw
        duration = end[key][1] - stamp
        if not 0 <= delta <= duration or duration <= 0:
            return None
        rates[key] = 100 * delta / duration
    return max(rates.values())


def stop(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait()


def weston_capture(env, path):
    sp.run(["weston-screenshooter"], cwd=path, env=env, check=True, timeout=3)
    image, = path.glob("wayland-screenshot-*.png")
    data = image.read_bytes()
    image.unlink()
    return data


def run(case, backend, seconds, sample, trial, folder):
    name = f"{case}-{backend}-{trial}"
    with ExitStack() as stack:
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory(dir="/tmp")))
        logpath = folder / (name + ".log")
        log = stack.enter_context(logpath.open("wb"))
        if backend == "weston":
            env = dict(os.environ, XDG_RUNTIME_DIR=str(tmp), WAYLAND_DISPLAY="baseline",
                       XDG_SESSION_TYPE="wayland")
            for key in ("WAYLAND_SOCKET", "DISPLAY"):
                env.pop(key, None)
            server = sp.Popen(["weston", "-B", "headless", "--renderer=pixman",
                               "--shell=kiosk-shell.so", "--modules="+str(ROOT/"build/seat.so"),
                               "--width=800", "--height=600", "--debug", "--no-config",
                               "-S", "baseline", "-i", "0"], env=env, stdout=log, stderr=log)
            stack.callback(stop, server)
            for _ in range(300):
                if (tmp / "baseline").is_socket():
                    break
                time.sleep(.01)
            capture = lambda: weston_capture(env, tmp)
        else:
            display = stack.enter_context(Display(800, 600, pacing=False))
            env = display.env
            server = display._server
            capture = lambda: display.observe()[0]
        client = sp.Popen(command(case), env=env, stdout=log, stderr=log, stdin=sp.DEVNULL)
        stack.callback(stop, client)

        def check():
            if server.poll() is not None or client.poll() is not None:
                raise RuntimeError(f"Unexpected exit, see {logpath}")

        time.sleep(1)
        check()
        if backend == "oneframe":
            display.wait_mapped()
            for _ in range(6):
                display.step(.03)
        capture()
        time.sleep(.4)
        check()
        renderer = next((s.split("GL_RENDERER:", 1)[1].strip()
                         for s in logpath.read_text(errors="replace").splitlines()
                         if "GL_RENDERER:" in s), None)
        if case in ("fifo", "immediate") and not renderer:
            raise RuntimeError(f"Missing GL renderer, see {logpath}")
        gpu0 = sample()
        cpu0 = (cpu(client.pid), cpu(server.pid), controller_cpu())
        start = time.monotonic()
        latency, hashes, sizes = [], [], []
        for i in range(seconds):
            time.sleep(max(0, start + i + .5 - time.monotonic()))
            t = time.monotonic()
            data = capture()
            latency.append(round((time.monotonic()-t)*1000, 2))
            if data[:8] != b"\x89PNG\r\n\x1a\n" or data[16:24] != b"\x00\x00\x03 \x00\x00\x02X":
                raise ValueError("Expected 800x600 PNG")
            sizes.append(len(data))
            hashes.append(sha256(data).hexdigest())
        time.sleep(max(0, start + seconds - time.monotonic()))
        elapsed = time.monotonic() - start
        check()
        cpu1 = (cpu(client.pid), cpu(server.pid), controller_cpu())
        gpu1 = sample()
        (folder / (name + ".png")).write_bytes(data)
        parts = [round(100*(b-a)/elapsed, 3) for a,b in zip(cpu0,cpu1)]
        return dict(case=case, backend=backend, trial=trial, seconds=round(elapsed, 4),
                    cpu_pct=round(sum(parts), 3), client_pct=parts[0], server_pct=parts[1],
                    controller_pct=parts[2], gpu_pct=gpu_delta(gpu0, gpu1)
                    if renderer and "D3D12" in renderer else None,
                    renderer=renderer, gpu_start=gpu0, gpu_end=gpu1,
                    latency_ms=latency, png_bytes=sizes, distinct=len(set(hashes)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wsl-gpu", action="store_true")
    parser.add_argument("--cases", nargs="+", choices=APPS, default=APPS)
    parser.add_argument("--seconds", type=int, default=5)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--out", type=Path, default=Path("build/results"))
    args = parser.parse_args()
    if args.seconds < 1 or args.repeats < 1:
        parser.error("Use positive seconds and repeats")
    args.out.mkdir(exist_ok=True, parents=True)
    with meter(args.wsl_gpu) as sample, (args.out/"raw.jsonl").open("w") as out:
        for i in range(args.repeats):
            for case in args.cases:
                for backend in (("weston", "oneframe") if i%2 == 0 else ("oneframe", "weston")):
                    row = run(case, backend, args.seconds, sample, i+1, args.out)
                    print(json.dumps(row), file=out, flush=True)
                    print(case, backend, row["cpu_pct"], row["gpu_pct"], row["distinct"],
                          row["latency_ms"], flush=True)


if __name__ == "__main__":
    main()
