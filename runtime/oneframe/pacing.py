"""Client environment for native One Frame displays."""

import os
from pathlib import Path

# Nix substitutes the packaged library directory at build time.
PACKAGED = ""


def configure(env):
    """Only modify the private client environment, after starting the compositor."""
    env["MESA_VK_WSI_PRESENT_MODE"] = "fifo"
    directory = (
        Path(PACKAGED)
        if PACKAGED
        else Path(__file__).resolve().parents[2] / "build/egl-shim"
    )
    preload = directory / "liboneframe-interval.so"
    if not (directory / "libEGL.so").is_file() or not preload.is_file():
        # A Python-only installation or a compositor-only build has no native shim.
        return
    if ":" in str(directory) or " " in str(directory):
        # The loader does not support quoting LD_PRELOAD entries.
        link = Path(env["XDG_RUNTIME_DIR"]) / "egl"
        link.symlink_to(directory, target_is_directory=True)
        directory = link
    env["ONEFRAME_FORCE_INTERVAL"] = "1"
    for key, path in (
        ("LD_LIBRARY_PATH", directory),
        ("LD_PRELOAD", directory / preload.name),
    ):
        previous = env.get(key)
        env[key] = str(path) + (os.pathsep + previous if previous else "")
