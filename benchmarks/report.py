"""Summarize complete pairs of Weston and One Frame runs as Markdown."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import median


def load(path):
    trials = defaultdict(lambda: defaultdict(dict))
    for line in path.read_text().splitlines():
        row = json.loads(line)
        pair = trials[row["case"]][row["trial"]]
        if row["backend"] in pair:
            raise ValueError("Duplicate backend in trial")
        pair[row["backend"]] = row
    if not trials:
        raise ValueError("Empty file")
    for case, group in trials.items():
        for trial, pair in group.items():
            if set(pair) != {"weston", "oneframe"}:
                raise ValueError(f"Unpaired {case} trial {trial}")
            a, b = pair.values()
            if (a["renderer"] != b["renderer"] or
                    len(a["latency_ms"]) != len(b["latency_ms"])):
                raise ValueError(f"Mismatched renderer or sample count in {case} trial {trial}")
    return trials


def summarize(rows):
    rates = [row["gpu_pct"] for row in rows]
    gpu = "—" if None in rates else f"{median(rates):.3f}"
    return [
        *(f"{median(r[key] for r in rows):.2f}" for key in ("cpu_pct", "client_pct")),
        gpu,
        f'{median(t for r in rows for t in r["latency_ms"]):.2f}',
        f'{median(n for r in rows for n in r["png_bytes"])/1024:.1f}',
        str(min(r["distinct"] for r in rows))
    ]


def table(trials):
    yield "| Case | Backend | Runs | CPU % | Client % | VM 3D % | Capture ms | PNG KiB | Min distinct |"
    yield "|---|---|---:|---:|---:|---:|---:|---:|---:|"
    for case, group in trials.items():
        for backend in ("weston", "oneframe"):
            rows = [pair[backend] for pair in group.values()]
            yield "| " + " | ".join([case, backend, str(len(rows)), *summarize(rows)]) + " |"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    print(*table(load(parser.parse_args().path)), sep="\n")
