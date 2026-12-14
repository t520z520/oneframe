import { createRequire } from "node:module";
import { spawn } from "node:child_process";
import { writeFileSync } from "node:fs";
import { randomBytes } from "node:crypto";
import { setTimeout as wait } from "node:timers/promises";
import { createServer } from "node:net";
import { once } from "node:events";
const { chromium } = createRequire(process.env.OF_DEPS + "/package.json")(
  "playwright-core",
);
const env = process.env;
const socket = createServer();
socket.listen(0, "127.0.0.1");
await once(socket, "listening");
const port = socket.address().port;
socket.close();
const token = randomBytes(32).toString("hex");
const config = {
  gateway: {
    mode: "local",
    bind: "loopback",
    port,
    auth: { mode: "token", token },
  },
  desktop: {
    host: {
      enabled: true,
      managed: false,
      port: Number(env.ONEFRAME_VNC_PORT),
      passwordFile: "${ONEFRAME_VNC_PASSWORD_FILE}",
    },
  },
  plugins: {
    allow: ["oneframe"],
    load: { paths: [env.OF_PLUGIN] },
    entries: {
      oneframe: { enabled: true },
      "cua-computer": { enabled: false },
    },
  },
};
env.OPENCLAW_CONFIG_PATH = env.HOME + "/config.json";
env.OPENCLAW_HOME = env.HOME;
writeFileSync(env.OPENCLAW_CONFIG_PATH, JSON.stringify(config), {
  mode: 0o600,
});
const gateway = spawn(
  "node",
  [env.OF_DEPS + "/node_modules/openclaw/openclaw.mjs", "gateway", "run"],
  { stdio: ["ignore", "inherit", "inherit"] },
);
const origin = "http://127.0.0.1:" + port;
let browser;
try {
  for (let n = 0; n < 100; n++) {
    if (gateway.exitCode !== null) throw Error("gateway failed");
    if (
      await fetch(origin).then(
        (r) => r.ok,
        () => false,
      )
    )
      break;
    await wait(350);
  }
  browser = await chromium.launch({
    executablePath: env.OF_CHROMIUM,
    headless: true,
    chromiumSandbox: process.getuid() !== 0,
    args: ["--disable-gpu"],
  });
  const page = await browser.newPage({
    viewport: { width: 1500, height: 950 },
  });
  await page.goto(
    origin + "/focus/desktop/control/source/gateway#token=" + token,
  );
  const surface = page.locator("canvas[width='1280'][height='720']").first();
  // Keyboard delivery is checked against the GTK form by the caller.
  await surface.waitFor({ state: "attached", timeout: 20000 });
  await page.waitForFunction(
    () =>
      Array.from(document.querySelectorAll("canvas")).some(
        (c) =>
          c.width === 1280 &&
          c
            .getContext("2d")
            .getImageData(0, 0, 480, 180)
            .data.some((v, i) => i % 4 !== 3 && v > 150),
      ),
    null,
    { timeout: 10000 },
  );
  await surface.focus();
  await page.keyboard.press("v");
  await page.waitForTimeout(150);
  await page.keyboard.press("Enter");
  await page.waitForTimeout(600);
  console.log("Control UI PASS");
} finally {
  await browser?.close();
  gateway.kill();
}
