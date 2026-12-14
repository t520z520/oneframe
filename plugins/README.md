# Observation adapters

These packages exercise the One Frame runtime from TypeScript and Python. They are development libraries. Neither registers a provider with its host yet. No OpenClaw, Hermes or CUA Driver installation is needed for the tests.

The host must choose a trusted client command and run the entire session inside its selected environment. Each session starts a new application and owns a private display. Only one observation may be in flight at a time.

## OpenClaw

Use Node 24 and put the runtime's `oneframe` executable on PATH. The adapter starts one child process per session. Its `--stdio` protocol accepts one `observe` line and returns a JSON line containing a base64 PNG and an `updated` flag. Closing stdin ends the session.

```ts
import { openSession } from "./openclaw/index.ts";

const session = openSession(["weston-simple-shm"]);
try {
  const { png, updated } = await session.snapshot();
  console.log(png.length, updated);
} finally {
  await session.close();
}
```

## Hermes

The Python adapter calls the runtime directly. The context manager closes the application and display on exit.

```python
from oneframe_hermes import open_session

with open_session("weston-simple-shm") as capture:
    png, updated = capture()
    print(len(png), updated)
```

## Verification

Run `nix flake check -L` for packaged adapters or `nix develop -c make test-plugins` for the working tree. Both tests observe a real Weston client twice in the same session and verify cleanup. They do not exercise framework discovery, authorization or routing.
