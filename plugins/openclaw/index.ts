import { spawn } from "node:child_process";
import { createInterface } from "node:readline";

// The caller owns the sandbox and chooses the application at session creation.
export function openSession(client: string[], runtime = ["oneframe"]) {
  if (!client.length || !runtime.length) throw new Error("Missing command");
  const child = spawn(runtime[0], [...runtime.slice(1), "--stdio", "--", ...client], {
    stdio: ["pipe", "pipe", "inherit"],
  });
  const lines = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
  let failure: Error | undefined;
  child.stdin.on("error", err => { failure = err; });
  child.on("error", err => { failure = err; });
  const closed = new Promise<void>(resolve => child.once("close", () => resolve()));
  let busy = false;
  return {
    async snapshot() {
      if (busy) throw new Error("Observation in progress");
      if (failure || !child.stdin.writable) throw failure ?? new Error("Session closed");
      busy = true;
      try {
        child.stdin.write("observe\n");
        const line = await lines.next();
        if (line.done) throw failure ?? new Error("One Frame exited before capture");
        const frame = JSON.parse(line.value);
        if (frame.error) throw new Error(frame.error);
        return { png: Buffer.from(frame.png, "base64"), updated: frame.updated as boolean };
      } finally {
        busy = false;
      }
    },
    close() {
      child.stdin.end();
      return closed;
    },
  };
}
