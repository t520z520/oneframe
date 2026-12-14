import assert from "node:assert/strict";
import test from "node:test";
import { openSession } from "./index.ts";

test("two snapshots in a single session", { timeout: 10000 }, async () => {
  const session = openSession(["weston-simple-shm"],
    process.env.ONEFRAME_SOURCE ? ["python3", "oneframe.py"] : ["oneframe"]);
  try {
    for (let i = 0; i < 2; i++) {
      const { png, updated } = await session.snapshot();
      assert.equal(png.subarray(0, 8).toString("hex"), "89504e470d0a1a0a");
      assert.equal(typeof updated, "boolean");
    }
  } finally {
    await session.close();
  }
  await assert.rejects(session.snapshot(), /closed/);
});
