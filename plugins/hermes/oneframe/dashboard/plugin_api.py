"""The Hermes dashboard owns authentication and the active profile scope."""

import json
import os
import socket

from fastapi import APIRouter, Response
from hermes_constants import get_hermes_home

router = APIRouter()


@router.post("/screen")
def screen(body: dict, response: Response):
    response.headers["Cache-Control"] = "no-store"
    private = get_hermes_home() / "oneframe"
    path = private / "panel.sock"
    try:
        st = private.stat()
        if (
            private.is_symlink()
            or st.st_uid != os.getuid()
            or st.st_mode & 0o077
            or path.is_symlink()
            or not path.is_socket()
        ):
            raise OSError
        request = json.dumps(body).encode() + b"\n"
        if len(request) > 4096:
            return {"error": "Request too large"}
        with socket.socket(socket.AF_UNIX) as conn:
            conn.settimeout(3)
            conn.connect(str(path))
            conn.sendall(request)
            with conn.makefile("rb") as stream:
                return json.loads(stream.read(32 * 1024 * 1024))
    except (OSError, ValueError):
        return {
            "error": "No desktop for this profile. Start oneframe-desktop --native --panel hermes."
        }
