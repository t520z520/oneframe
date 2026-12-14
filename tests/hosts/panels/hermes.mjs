import { createRequire } from "node:module";
import { createInterface } from "node:readline";
import assert from "node:assert/strict";
const require = createRequire(process.env.OF_DEPS + "/package.json");
const { chromium } = require("playwright-core");
const { build } = require("esbuild");
const input = createInterface({ input: process.stdin })[Symbol.asyncIterator]();
const browser = await chromium.launch({
  executablePath: process.env.OF_CHROMIUM,
  headless: true,
  chromiumSandbox: process.getuid() !== 0,
  args: ["--disable-gpu"],
});
try {
  const page = await browser.newPage({ viewport: { width: 900, height: 660 } });
  page.setDefaultTimeout(7500);
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  let queue = Promise.resolve();
  const ops = [],
    events = [];
  await page.exposeFunction("request", (data) => {
    queue = queue.then(async () => {
      ops.push(data.op);
      if (data.event) events.push(data.event.kind);
      console.log(JSON.stringify(data));
      return JSON.parse((await input.next()).value);
    });
    return queue;
  });
  const result = await build({
    stdin: {
      contents: `import {createRoot} from "react-dom/client";
        import plugin from "./desktop/plugin.js";
        const regs = {};
        plugin.register({register(x){regs[x.id] = x}, rest(path, opts) {
          if(path !== "/screen" || opts.method !== "POST") throw Error("Unexpected route");
          return window.request(opts.body);
        }});
        if(regs.nav.data.path !== regs.page.data.path || !regs.pane.render) throw Error("Missing contributions");
        createRoot(document.body).render(regs.page.render());`,
      resolveDir: process.env.HERMES_HOME + "/plugins/oneframe",
    },
    write: false,
    format: "esm",
    bundle: true,
    nodePaths: [process.env.OF_DEPS + "/node_modules"],
    plugins: [
      {
        name: "sdk",
        setup(b) {
          b.onResolve({ filter: /^@hermes\/plugin-sdk$/ }, () => ({
            path: "areas",
            namespace: "sdk",
          }));
          b.onLoad({ filter: /.*/, namespace: "sdk" }, () => ({
            contents:
              'export const PANES_AREA="panes", ROUTES_AREA="routes", SIDEBAR_NAV_AREA="sidebar.nav";',
          }));
        },
      },
    ],
  });
  await page.addScriptTag({
    type: "module",
    content: result.outputFiles[0].text,
  });
  const img = page.getByRole("img");
  const button = (name) => page.getByRole("button", { name, exact: true });
  await img.waitFor();
  await page.waitForTimeout(1200);
  assert(ops.length >= 2 && ops.every((v) => v === "agent"));
  await button("Live Preview").click();
  await page.getByText("Live · Read only").waitFor();
  await img.click();
  await page.waitForTimeout(420);
  assert(ops.filter((v) => v === "live").length > 1 && !ops.includes("input"));
  await button("Take Over").click();
  await button("Hand Back").waitFor();
  await img.waitFor();
  await button("Hand Back").click();
  await page.getByText(/^Captured /).waitFor();
  await button("Take Over").click();
  await button("Hand Back").waitFor();
  await img.waitFor();
  const bounds = await img.boundingBox();
  await img.click({ position: { x: bounds.width - 8, y: bounds.height - 8 } });
  await page.keyboard.press("v");
  await page.waitForTimeout(220);
  await page.keyboard.press("Enter");
  await page.waitForTimeout(450);
  await button("Hand Back").click();
  await page.getByText("Waiting for an agent screenshot").first().waitFor();
  assert(ops.includes("release") && ops.includes("input"));
  assert.deepEqual(
    events.filter((e) => e !== "move"),
    ["down", "up", "key", "key"],
  );
  assert.deepEqual(errors, []);
  console.error("One Frame panel PASS");
} finally {
  await browser.close();
  process.stdin.destroy();
}
