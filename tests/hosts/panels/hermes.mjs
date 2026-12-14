import { createRequire } from "node:module";
import { createInterface } from "node:readline";
import { render } from "./render.mjs";
const { chromium } = createRequire(process.env.OF_DEPS + "/package.json")(
  "playwright-core",
);
const input = createInterface({ input: process.stdin })[Symbol.asyncIterator]();
const line = async () => JSON.parse((await input.next()).value);
const { port } = await line();
const browser = await chromium.launch({
  executablePath: process.env.OF_CHROMIUM,
  headless: true,
  chromiumSandbox: process.getuid() !== 0,
  args: ["--disable-gpu"],
});
try {
  const page = await browser.newPage();
  const origin = "http://127.0.0.1:" + port;
  await page.goto(origin + "/");
  page.on("pageerror", (e) => console.error(e.message));
  let queue = Promise.resolve();
  await render(page, origin, (method, params) => {
    queue = queue.then(async () => {
      console.log(JSON.stringify([method, params]));
      return line();
    });
    return queue;
  });
} finally {
  await browser.close();
  process.stdin.destroy();
}
