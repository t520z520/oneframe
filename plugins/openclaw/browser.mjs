// Optional isolated Chromium for Linux hosts whose embedded CUA has no MCP
// confirmation channel for downloads. Never attach to a user's browser.
import { randomUUID } from "node:crypto";
import { isAbsolute } from "node:path";

const handle = () => "openclaw:computer-resource:v1:" + randomUUID();
const ok = (details, observation) =>
  JSON.stringify({ ok: true, details, observation });
function check(condition, message = "Refresh the browser observation") {
  if (!condition) throw Error("COMPUTER_INVALID_REQUEST: " + message);
}

export class BrowserSession {
  constructor(executablePath, host) {
    check(isAbsolute(executablePath), "Expected absolute Chromium executable");
    this.path = executablePath;
    this.host = host;
    this.elements = new Map();
    this.files = new Map();
    this.downloads = new Map();
  }

  async close() {
    this.owner = undefined;
    this.invalidate();
    this.files.clear();
    this.downloads.clear();
    this.bytes = 0;
    this.dialog = undefined;
    const browser = this.browser;
    this.browser = this.page = undefined;
    await browser?.close();
  }

  invalidate() {
    this.observationId = undefined;
    for (const element of this.elements.values())
      element.dispose().catch(() => {});
    this.elements.clear();
  }

  async prepare(p, windows) {
    check(!this.owner || this.owner === p.executionId, "Browser is busy");
    check(
      p.profile !== "isolated_named" && !p.profileName,
      "Only isolated_new is supported",
    );
    const seed = windows.find((w) => w.windowRef === p.windowRef);
    check(
      seed && /chrom(e|ium)/i.test(seed.appName),
      "Select a Chromium window",
    );
    await this.close();
    check(
      process.getuid() !== 0 &&
        (process.env.DISPLAY || process.env.WAYLAND_DISPLAY),
      "Use a non-root desktop session",
    );
    const { chromium } = this.host("playwright-core");
    const env = {};
    for (const name of [
      "PATH",
      "DISPLAY",
      "WAYLAND_DISPLAY",
      "XDG_SESSION_TYPE",
      "XAUTHORITY",
      "XDG_RUNTIME_DIR",
      "LD_LIBRARY_PATH",
      "ONEFRAME_FORCE_INTERVAL",
      "MESA_VK_WSI_PRESENT_MODE",
      "FONTCONFIG_FILE",
      "XDG_DATA_DIRS",
      "LANG",
      "HOME",
      "DBUS_SESSION_BUS_ADDRESS",
    ]) {
      if (process.env[name]) env[name] = process.env[name];
    }
    const browser = await chromium.launch({
      executablePath: this.path,
      env,
      headless: false,
      chromiumSandbox: true,
      args: [
        "--disable-gpu",
        ...(env.WAYLAND_DISPLAY ? ["--ozone-platform=wayland"] : []),
      ],
    });
    this.browser = browser;
    try {
      this.owner = p.executionId;
      this.browserRef = randomUUID();
      this.pageRef = randomUUID();
      const page = await browser.newPage({
        acceptDownloads: true,
        viewport: null,
      });
      this.page = page;
      page.setDefaultTimeout(8000);
      page.on("framenavigated", () => this.invalidate());
      page.on("dialog", (dialog) => {
        this.dialog = { dialog, ref: randomUUID() };
      });
      this.title = "One Frame " + randomUUID();
      await page.setContent("<title>" + this.title + "</title>");
      this.windowRef = undefined;
      return ok({
        prepared: true,
        action: "launched_isolated_browser",
        title: this.title,
      });
    } catch (error) {
      await this.close();
      throw error;
    }
  }

  async call(p, windows) {
    if (p.action === "browser_prepare") return this.prepare(p, windows);
    const page = this.page;
    check(
      page && this.owner === p.executionId,
      "Prepare an isolated browser first",
    );
    const target = { browserRef: this.browserRef, pageRef: this.pageRef };
    if (p.action === "get_browser_state" && p.windowRef) {
      check(!this.dialog, "Resolve the current dialog first");
      const match = windows.find((w) => w.windowRef === p.windowRef);
      check(
        match &&
          (this.windowRef === p.windowRef ||
            (!this.windowRef && match.title.startsWith(this.title))),
      );
      this.windowRef = p.windowRef;
      return ok({
        browserRef: this.browserRef,
        pages: [
          {
            pageRef: this.pageRef,
            title: await page.title(),
            url: page.url(),
            active: true,
          },
        ],
        mutationAllowed: true,
      });
    }
    check(p.browserRef === this.browserRef && p.pageRef === this.pageRef);
    if (p.action === "browser_dialog") {
      const d = this.dialog;
      if (p.dialogAction === "inspect")
        return ok(
          d
            ? {
                present: true,
                dialogRef: d.ref,
                message: d.dialog.message(),
                type: d.dialog.type(),
              }
            : { present: false },
        );
      check(d && p.dialogRef === d.ref);
      if (p.dialogAction === "accept") await d.dialog.accept(p.promptText);
      else await d.dialog.dismiss();
      this.dialog = undefined;
      return ok({ present: false });
    }
    check(!this.dialog, "Resolve the current dialog first");
    if (p.action === "browser_navigate") {
      const url = new URL(p.url);
      check(
        ["https:", "http:"].includes(url.protocol) &&
          !url.username &&
          !url.password,
        "Expected an HTTP(S) URL without credentials",
      );
      await page.goto(url.href, { waitUntil: "domcontentloaded" });
      return ok({ url: page.url(), refsInvalidated: true });
    }
    if (p.action === "get_browser_state") {
      check(
        !p.query &&
          !p.continuation &&
          !p.elementRef &&
          p.snapshotFormat !== "semantic_v2",
        "Use dom_refs_v1 for the isolated browser",
      );
      this.invalidate();
      const observationId = (this.observationId = randomUUID());
      const elements = [];
      const nodes = await page.$$(
        "a[href],button,input:not([type=hidden]),textarea,select,[role=button],[contenteditable=true]",
      );
      for (const node of nodes) {
        if (elements.length >= 500) {
          await node.dispose();
          continue;
        }
        const elementRef = randomUUID();
        const description = await node.evaluate((e) => ({
          node: e.localName,
          label: (
            e.getAttribute("aria-label") ||
            e.innerText ||
            e.name ||
            e.placeholder ||
            e.type ||
            ""
          ).slice(0, 256),
        }));
        this.elements.set(elementRef, node);
        elements.push({ elementRef, kind: "action", ...description });
      }
      const observation = { kind: "browser", observationId };
      if (p.includeScreenshot !== false) {
        const png = await page.screenshot();
        Object.assign(observation, {
          format: "png",
          base64: png.toString("base64"),
          width: png.readUInt32BE(16),
          height: png.readUInt32BE(20),
        });
      }
      check(this.observationId === observationId);
      return ok(
        {
          ...target,
          elements,
          url: page.url(),
          truncated: nodes.length > 500,
          snapshot: { format: "dom_refs_v1" },
        },
        observation,
      );
    }
    check(p.observationId && p.observationId === this.observationId);
    const node = this.elements.get(p.elementRef);
    check(
      node || (!p.elementRef && Number.isFinite(p.x) && Number.isFinite(p.y)),
    );
    try {
      switch (p.action) {
        case "browser_click":
          if (p.inputRoute === "dom_event") {
            check(node);
            await node.evaluate((e) => {
              setTimeout(() => e.click(), 0);
            });
          } else if (node) await node.click({ noWaitAfter: true });
          else await page.mouse.click(p.x, p.y);
          break;
        case "browser_type":
          if (p.replace) await node.fill("");
          await node.focus();
          if (p.mode === "keystrokes") await page.keyboard.type(p.text);
          else await page.keyboard.insertText(p.text);
          break;
        case "browser_pointer": {
          check(p.inputRoute !== "dom_event", "Use trusted pointer delivery");
          if (node) await node.hover();
          else await page.mouse.move(p.x, p.y);
          switch (p.pointerAction) {
            case "hover":
              break;
            case "scroll":
              await page.mouse.wheel(p.deltaX ?? 0, p.deltaY ?? 0);
              break;
            case "drag": {
              const end = this.elements.get(p.destinationElementRef);
              check(
                end ||
                  (!p.destinationElementRef &&
                    Number.isFinite(p.toX) &&
                    Number.isFinite(p.toY)),
              );
              await page.mouse.down();
              try {
                if (end) await end.hover();
                else await page.mouse.move(p.toX, p.toY);
              } finally {
                await page.mouse.up();
              }
              break;
            }
            default: {
              const options =
                p.pointerAction === "right_click"
                  ? { button: "right" }
                  : { clickCount: 2 };
              if (node) await node.click(options);
              else await page.mouse.click(p.x, p.y, options);
            }
          }
          break;
        }
        case "browser_download": {
          check(this.files.size < 16, "Too many downloads");
          const [download] = await Promise.all([
            page.waitForEvent("download"),
            node.click(),
          ]);
          try {
            const stream = await download.createReadStream();
            const chunks = [];
            let size = 0;
            for await (const chunk of stream) {
              size += chunk.length;
              check(
                size + this.bytes <= 16 * 1024 * 1024,
                "Download budget exceeded",
              );
              chunks.push(chunk);
            }
            const file = handle();
            const filename = download.suggestedFilename();
            const name = /^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$/.test(filename)
              ? filename
              : "download.bin";
            this.files.set(file, {
              name,
              mimeType: "application/octet-stream",
              buffer: Buffer.concat(chunks),
            });
            const directory = handle();
            this.downloads.set(directory, file);
            this.bytes += size;
            return ok({
              resourceHandle: directory,
              fileResourceHandles: [file],
              size,
            });
          } finally {
            await download.delete();
          }
        }
        case "browser_set_input_files": {
          const files = p.resourceHandles.map((id) => this.files.get(id));
          check(files.every(Boolean), "Unknown file handle");
          check(
            files.reduce((sum, file) => sum + file.buffer.length, 0) <=
              16 * 1024 * 1024,
            "Upload budget exceeded",
          );
          await node.setInputFiles(files);
          return ok({ fileCount: files.length });
        }
        default:
          throw Error("Unsupported browser action");
      }
      return ok({ route: p.inputRoute ?? "trusted", refsInvalidated: true });
    } finally {
      this.invalidate();
    }
  }
}
