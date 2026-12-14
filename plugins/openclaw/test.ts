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

import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { loadHost } from "./host.mjs";

test("the CUA adapter selects only a matching extension from the host", (t) => {
  const root = mkdtempSync(join(tmpdir(), "oneframe-host-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const sdk = join(root, "dist/plugin-sdk/computer-use.js");
  const dir = join(root, "dist/extensions/cua-computer");
  mkdirSync(dir, { recursive: true });
  mkdirSync(join(root, "dist/plugin-sdk"));
  writeFileSync(join(root, "package.json"), JSON.stringify({
    name: "openclaw", version: "1.0.0", type: "module",
    exports: { "./plugin-sdk/computer-use": "./dist/plugin-sdk/computer-use.js" },
  }));
  writeFileSync(sdk, "export function parseComputerActParamsJSON() {}");
  writeFileSync(join(dir, "openclaw.plugin.json"), '{"id":"cua-computer"}');
  const manifest = (version: string, file: string) =>
    writeFileSync(join(dir, "package.json"), JSON.stringify({
      name: "@openclaw/cua-computer", type: "module",
      openclaw: { extensions: [file], build: { bundledDist: true, openclawVersion: version } },
    }));
  const load = () => loadHost(sdk);
  assert.throws(load, /matching bundled/);
  manifest("2.0.0", "./main.js");
  assert.throws(load, /Mismatched/);
  manifest("1.0.0", sdk);
  assert.throws(load, /Invalid bundled/);
  writeFileSync(join(dir, "main.js"), 'export default {id:"cua-computer", register(){}}');
  manifest("1.0.0", "./main.js");
  assert.equal(load().cua.id, "cua-computer");
});
