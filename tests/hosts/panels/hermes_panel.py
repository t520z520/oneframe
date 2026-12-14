"""Feed the SDK test shell from the actual authenticated Hermes dashboard."""

import json
import subprocess
import sys

from fastapi.testclient import TestClient
from hermes_cli import web_server
from tools.computer_use.tool import handle_computer_use, release_computer_use_session

app = web_server.app
app.state.bound_host = "127.0.0.1"
client = TestClient(app, base_url="http://127.0.0.1")
url = "/api/plugins/oneframe/screen"
assert client.post(url, json={"op": "agent"}).status_code == 401
client.headers["X-Hermes-Session-Token"] = web_server._SESSION_TOKEN


def post(**data):
    res = client.post(url, json=data)
    assert res.status_code == 200, (res.status_code, res.text[:250])
    assert "no-store" in res.headers["cache-control"]
    return res.json()


def call(action):
    res = handle_computer_use({"action": action}, session_id="panel-test")
    return json.loads(res) if isinstance(res, str) else res


first = post(op="agent")
assert not first.get("frame") and first.get("session"), first
image = call("capture")
assert image.get("_multimodal"), str(image)[:200]
capture = post(op="agent")
assert capture["frame"].startswith("data:image/"), list(capture)
assert capture["frame"].split(",")[1] in str(image["content"])
assert (
    post(op="agent", serial=capture["serial"], session=first["session"])["frame"]
    is None
)
print("Agent View matches real Hermes tool output", file=sys.stderr)
released = 0
with subprocess.Popen(
    ["node", sys.argv[1]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
) as proc:
    for line in proc.stdout:
        data = json.loads(line)
        result = post(**data)
        assert "error" not in result, result.get("error")
        if data["op"] == "take" and result.get("token"):
            session = first["session"]
            assert "error" in post(op="take", session=session)
            assert "error" in post(op="live", session=session)
            assert "error" in post(op="agent")
            assert "error" in post(op="release", session=session, token="wrong")
            assert "human has control" in str(call("capture")).lower()
        if data["op"] == "release" and not result.get("error"):
            assert "error" in post(
                op="live", session=first["session"], token=data["token"]
            )
            assert not post(op="agent").get("frame")
            released += 1
            if released == 1:
                captured = call("capture")
                assert captured.get("_multimodal") or captured.get(
                    "screen_unchanged"
                ), str(captured)[:250]
                assert post(op="agent").get("frame")

        print(json.dumps(result), file=proc.stdin, flush=True)
    assert proc.wait(timeout=10) == 0
assert released == 2
release_computer_use_session("panel-test")
print("Session closed", file=sys.stderr)
