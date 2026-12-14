"""Isolated test profiles. Run inside oneframe-desktop with the host paths in the README."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def exercise(name, cmd, env, inputs):
    print("Testing", name, flush=True)
    with sp.Popen(["yad", "--entry", "--title=OneFrameTest", "--width=480",
                   "--height=200", "--text=Enter a value"], stdout=sp.PIPE, env=env) as app:
        try:
            time.sleep(1)
            assert app.poll() is None
            if inputs:
                cmd.append("--input")
            sp.run(cmd, check=True, env=dict(env, OF_TEST_PID=str(app.pid)), timeout=150)
            if inputs:
                value = app.communicate(timeout=5)[0].decode().strip()
                if value != name.upper():
                    raise RuntimeError(f"Unexpected form result: {value!r}")
                print(name, "form submission verified", flush=True)
        finally:
            if app.poll() is None:
                app.terminate()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--openclaw", type=Path, help="installed openclaw package directory")
    parser.add_argument("--hermes-python", type=Path)
    parser.add_argument("--takeover", action="store_true", help="verify Hermes under --vnc takeover")
    parser.add_argument("--driver", type=Path, help="absolute path to the cua-driver executable")
    parser.add_argument("--input", action="store_true", help="submit the private X11 test forms")
    args = parser.parse_args()
    if not os.environ.get("ONEFRAME_CONTROL"):
        parser.error("run inside oneframe-desktop")
    if args.takeover and (not args.hermes_python or not os.getenv("ONEFRAME_VNC")):
        parser.error("--takeover requires Hermes and a One Frame VNC socket")
    if not args.openclaw and not args.hermes_python:
        parser.error("select at least one framework")
    if args.input and not os.getenv("DISPLAY"):
        parser.error("the input test requires X11 for PID verification")
    if args.input and args.hermes_python and not sys.stdin.isatty():
        parser.error("Hermes needs an interactive terminal for per-action approval")
    with tempfile.TemporaryDirectory(prefix="of-test-") as directory:
        base = Path(directory)
        env = {k: v for k, v in os.environ.items() if k in {
            "PATH", "LD_LIBRARY_PATH", "XDG_DATA_DIRS", "XDG_RUNTIME_DIR", "DISPLAY",
            "XDG_SESSION_TYPE", "XAUTHORITY", "WAYLAND_DISPLAY", "FONTCONFIG_FILE",
            "CUA_DRIVER_RS_ENABLE_WAYLAND", "ONEFRAME_CONTROL", "ONEFRAME_DISPLAY", "ONEFRAME_VNC",
            "LANG", "LC_ALL", "DBUS_SESSION_BUS_ADDRESS", "GDK_BACKEND", "QT_QPA_PLATFORM"}}
        env.update(HOME=directory, CUA_DRIVER_RS_TELEMETRY_ENABLED="0", GSETTINGS_BACKEND="memory")
        if args.openclaw:
            original = base / "baseline.json"
            original.write_text(json.dumps({"plugins": {
                "allow": ["cua-computer"], "entries": {"cua-computer": {"enabled": True}}
            }}))
            config = base / "openclaw.json"
            config.write_text(json.dumps({"plugins": {
                "allow": ["oneframe"], "load": {"paths": [str(ROOT / "plugins/openclaw")]},
                "entries": {"oneframe": {"enabled": True}, "cua-computer": {"enabled": False}}
            }}))
            exercise("OpenClaw", [sys.executable, str(HERE / "openclaw.py"), str(args.openclaw)],
                     dict(env, OPENCLAW_HOME=directory, OPENCLAW_CONFIG_PATH=str(original), OF_TEST_CONFIG=str(config)), args.input)
        if args.hermes_python:
            if not args.driver:
                parser.error("--hermes-python also requires --driver")
            home = base / "hermes"
            plugin = home / "plugins/oneframe"
            shutil.copytree(ROOT / "plugins/hermes/oneframe", plugin, ignore=shutil.ignore_patterns("__pycache__"))
            (home / "config.yaml").write_text(
                "computer_use:\n  backend: oneframe\nbot_desktop:\n  auto_start: false\n  placement: gateway\nterminal:\n  backend: local\n"
                "agent:\n  image_input_mode: native\nmodel:\n  default: gpt-4o\n  provider: openai\n")
            exercise("Hermes", [str(args.hermes_python), str(HERE / "hermes.py")] + (["--takeover"] if args.takeover else []),
                     dict(env, HERMES_HOME=str(home), HERMES_CUA_DRIVER_CMD=str(args.driver),
                          HERMES_INTERACTIVE="1" if args.input else "0"), args.input)


if __name__ == "__main__":
    main()
