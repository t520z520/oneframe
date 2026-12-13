"""Summarize paired Chromium trials from the runner's raw JSON lines."""

import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import median


def load(path):
    groups = defaultdict(list)
    versions = set()
    seen = set()
    for line in path.read_text().splitlines():
        row = json.loads(line)
        versions.add(row["version"])
        case = row["case"]
        key = (case, row["backend"], row["trial"])
        if key in seen:
            raise ValueError(f"Duplicate row {key}")
        seen.add(key)
        if len(row["markers"]) != len(row["latency_ms"]) or not row["markers"]:
            raise ValueError(f"Incomplete screenshot series {key}")
        if case != "idle" and len(row["markers"]) > 1 and len(set(row["markers"])) == 1:
            raise ValueError(f"No marker change in {key}")
        groups[key[:2]].append(row)
    if len(versions) != 1:
        raise ValueError("Expected one Chromium version")
    schedules = {
        tuple(sorted((r["trial"], len(r["markers"])) for r in rows))
        for rows in groups.values()
    }
    if len(schedules) != 1:
        raise ValueError("Mismatched or missing trials")
    return groups


def summarize(rows):
    gpu = [row["gpu_pct"] for row in rows]
    return dict(
        cpu=median(r["cpu_pct"] for r in rows),
        browser=median(r["browser_pct"] for r in rows),
        gpu=median(gpu) if None not in gpu else None,
        latency=median(t for r in rows for t in r["latency_ms"]),
        fps=median(r["raf"] / r["seconds"] for r in rows),
        distinct=min(r["distinct"] for r in rows),
    )


def table(groups):
    yield "| Case | Backend | CPU % | Browser % | VM 3D % | PNG ms | rAF/s | Min distinct |"
    yield "|---|---|---:|---:|---:|---:|---:|---:|"
    for (case, backend), rows in groups.items():
        s = summarize(rows)
        gpu = "—" if s["gpu"] is None else f"{s['gpu']:.3f}"
        yield (
            f"| {case} | {backend} | {s['cpu']:.2f} | {s['browser']:.2f} | {gpu} | "
            f"{s['latency']:.1f} | {s['fps']:.1f} | {s['distinct']} |"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    print(*table(load(parser.parse_args().path)), sep="\n")
