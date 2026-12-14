import { createRequire } from "node:module";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(process.env.OF_DEPS + "/package.json");
const { build } = require("esbuild");
export async function render(page, origin, rpc) {
  const result = await build({
    stdin: {
      contents: `import {createRoot} from "react-dom/client";
    import {BotScreenPane} from "./screen-pane";
    createRoot(document.body).render(<BotScreenPane bot={{name:"default"}}/>);`,
      loader: "tsx",
      resolveDir: process.env.OF_HERMES_SRC,
    },
    write: false,
    format: "esm",
    bundle: true,
    jsx: "automatic",
    nodePaths: [process.env.OF_DEPS + "/node_modules"],
    plugins: [
      {
        name: "shell",
        setup(build) {
          build.onResolve(
            {
              filter:
                /^(@hermes\/plugin-sdk|\.\/(i18n|screen-install|routing|route-lease|data))$/,
            },
            () => ({ path: resolve(here, "sdk.jsx") }),
          );
        },
      },
    ],
  });
  await page.exposeFunction("rpc", rpc);
  await page.addScriptTag({
    type: "module",
    content: result.outputFiles[0].text,
  });
  await page.waitForTimeout(400);
  const canvas = page.locator("canvas[width='1280'][height='720']").first();
  await canvas.waitFor({ state: "attached", timeout: 9000 });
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
  await page.getByText("takeOver", { exact: true }).click({ timeout: 4000 });
  await page.getByText("handBack", { exact: true }).waitFor({ timeout: 4000 });
  await page.waitForTimeout(500);
  await canvas.focus();
  await page.keyboard.press("v");
  await page.waitForTimeout(150);
  await page.keyboard.press("Enter");
  await page.waitForTimeout(500);
  await page.getByText("handBack", { exact: true }).click();
  await page.getByText("takeOver", { exact: true }).waitFor();
  console.error("BotScreenPane PASS");
}
