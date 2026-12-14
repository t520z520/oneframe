"""Start Hermes with native status and thumbnails for this launcher only."""

import base64
import io
import os
import runpy
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path


def install():
    from bots.desktop import runtime, thumbnail
    from PIL import Image

    status, env, running, grab = (
        runtime.status,
        runtime.desktop_env,
        runtime.is_running,
        thumbnail.thumbnail_data_url,
    )

    def native():
        published = runtime.host_published_env()
        name = published.get("WAYLAND_DISPLAY")
        return bool(
            name
            and name == os.getenv("ONEFRAME_DISPLAY")
            and Path(name).is_socket()
            and published.get("ONEFRAME_CONTROL") == os.environ["ONEFRAME_CONTROL"]
            and Path(os.environ["ONEFRAME_CONTROL"]).is_socket()
        )

    def desktop_env(base_env=None):
        result = env(base_env)
        if native():
            result.pop("DISPLAY", None)
            result.pop("XAUTHORITY", None)
            result["WAYLAND_DISPLAY"] = os.environ["ONEFRAME_DISPLAY"]
        return result

    def desktop_status(profile=None):
        result = status(profile)
        if not native() or not result.pid or not result.socket:
            return result
        missing = [tool for tool in ("wayvnc", "grim") if not shutil.which(tool)]
        return replace(
            result,
            installed=not missing,
            missing=missing,
            running=True,
            display=os.environ["ONEFRAME_DISPLAY"],
            install_command=None,
            blocker=None,
        )

    def capture(max_size=thumbnail.THUMB_MAX, quality=72):
        if not native():
            return grab(max_size, quality)
        with thumbnail._grab_lock:
            data = subprocess.check_output(["grim", "-"], timeout=5)
            with Image.open(io.BytesIO(data)) as img:
                img.thumbnail(max_size)
                out = io.BytesIO()
                img.convert("RGB").save(out, "JPEG", quality=quality)
                return "data:image/jpeg;base64," + base64.b64encode(
                    out.getvalue()
                ).decode("ascii")

    runtime.status = desktop_status
    runtime.desktop_env = desktop_env
    runtime.is_running = lambda: native() or running()
    thumbnail.thumbnail_data_url = capture


if __name__ == "__main__":
    install()
    if sys.argv[1:2] == ["--script"]:
        del sys.argv[:2]
        runpy.run_path(sys.argv[0], run_name="__main__")
    else:
        from hermes_cli.main import main

        sys.exit(main())
