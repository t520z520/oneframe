"""Use the real profile RPC and the dashboard's single-use ticket endpoint."""

import json
import socket
import subprocess
import sys
import threading
import time

import uvicorn
from fastapi import FastAPI
from hermes_cli.web_routers.display import router
from hermes_cli.web_server import app
from tui_gateway import server


def rpc(method, **params):
    response = server.handle_request(
        dict(jsonrpc="2.0", id=2, method=method, params=params)
    )
    if "error" in response:
        raise RuntimeError(response["error"])
    return response["result"]


app.state.bound_host = "127.0.0.1"
test = FastAPI()
test.include_router(router)


@test.get("/")
def document():
    from fastapi.responses import HTMLResponse

    return HTMLResponse("<body></body>")


sock = socket.socket()
sock.bind(("127.0.0.1", 0))
port = sock.getsockname()[1]
svc = uvicorn.Server(uvicorn.Config(test, access_log=False, log_level="warning"))
thread = threading.Thread(target=svc.run, kwargs={"sockets": [sock]}, daemon=True)
thread.start()
for _ in range(100):
    if svc.started:
        break
    time.sleep(0.05)
assert svc.started
status = rpc("display.status")
assert status["installed"] and status["running"], status.get("missing")
assert rpc("display.thumbnail")["data_url"].startswith("data:image/jpeg;base64,")
try:
    proc = subprocess.Popen(
        ["node", sys.argv[1]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    print(json.dumps({"port": port}), file=proc.stdin, flush=True)
    for line in proc.stdout:
        method, params = json.loads(line)
        assert method in (
            "display.status",
            "display.observe",
            "display.lease.acquire",
            "display.lease.release",
        )
        result = rpc(method, **params)
        print(json.dumps(result), file=proc.stdin, flush=True)
    assert proc.wait(timeout=10) == 0
finally:
    svc.should_exit = True
    thread.join(timeout=3)
