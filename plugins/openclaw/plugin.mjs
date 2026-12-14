import { randomUUID } from "node:crypto";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { setTimeout as delay } from "node:timers/promises";
const run = promisify(execFile);
const pointerActions = new Set([
  "mouse_move",
  "left_click",
  "middle_click",
  "right_click",
  "double_click",
  "triple_click",
  "left_mouse_down",
  "left_mouse_up",
  "scroll",
  "left_click_drag",
]);
const imageOptions = {
  encoding: "buffer",
  timeout: 5000,
  maxBuffer: 32 * 1024 * 1024,
};

function png(data) {
  return {
    format: "png",
    base64: data.toString("base64"),
    width: data.readUInt32BE(16),
    height: data.readUInt32BE(20),
  };
}
function crop(image, p) {
  const area = [p.x1, p.y1, p.x2, p.y2].map(Math.round);
  if (
    !area.every(Number.isFinite) ||
    area[0] < 0 ||
    area[1] < 0 ||
    area[2] <= area[0] ||
    area[3] <= area[1] ||
    area[2] > image.width ||
    area[3] > image.height
  )
    throw Error("Invalid zoom rectangle");
  return new Promise((ok, fail) => {
    const code =
      "from PIL import Image; import sys; Image.open(sys.stdin.buffer).crop(tuple(map(int,sys.argv[1:]))).save(sys.stdout.buffer,'PNG')";
    const child = execFile(
      process.env.ONEFRAME_IMAGE_PYTHON,
      ["-c", code, ...area.map(String)],
      imageOptions,
      (error, out) => (error ? fail(error) : ok(png(out))),
    );
    child.stdin.on("error", fail);
    child.stdin.end(Buffer.from(image.base64, "base64"));
  });
}

async function pointer(p, screen, observation, signal) {
  const state = await desktopState();
  let scale = 1,
    dx = 0,
    dy = 0;
  if (p.modifiers || p.elementRef)
    throw Error("Unsupported pointer modifiers or element");
  if (p.windowRef) {
    if (
      !observation ||
      observation.executionId !== p.executionId ||
      observation.windowRef !== p.windowRef ||
      observation.id !== p.observationId ||
      !state.views.some((v) => v.active && v.id === observation.view)
    )
      throw Error("Refresh the active Wayland window");
    dx = observation.dx;
    dy = observation.dy;
  } else {
    if (
      !screen ||
      screen.executionId !== p.executionId ||
      !p.displayFrameId ||
      p.displayFrameId !== screen.id ||
      (p.refWidth && p.refWidth !== screen.width) ||
      p.screenIndex
    )
      throw Error("Refresh the display frame");
    scale = state.width / screen.width;
  }
  const point = (x, y) => {
    if (
      p.windowRef &&
      !(
        x >= 0 &&
        y >= 0 &&
        x < observation.image.width &&
        y < observation.image.height
      )
    )
      throw Error("Pointer outside the window observation");
    const a = Math.round(x * scale + dx),
      b = Math.round(y * scale + dy);
    if (!(a >= 0 && a < state.width && b >= 0 && b < state.height))
      throw Error("Pointer outside the display");
    return [a, b];
  };
  const emit = (xy, button = 0, value = 0, axis = 0) =>
    desktopState([...xy, button, value, axis]);
  const xy = point(p.x, p.y);
  signal?.throwIfAborted();
  switch (p.action) {
    case "mouse_move":
      await emit(xy);
      break;
    case "left_mouse_down":
      await emit(xy, 1, 1);
      break;
    case "left_mouse_up":
      await emit(xy, 1);
      break;
    case "scroll": {
      const n = p.scrollAmount ?? 1;
      if (!p.scrollDirection || n > 100) throw Error("Invalid scroll");
      await emit(
        xy,
        0,
        ["up", "left"].includes(p.scrollDirection) ? -n : n,
        ["up", "down"].includes(p.scrollDirection) ? 1 : 2,
      );
      break;
    }
    case "left_click_drag": {
      const from = point(p.fromX, p.fromY);
      await emit(from, 1, 1);
      try {
        for (let i = 1; i <= 8; i++) {
          await delay(Math.min(p.durationMs ?? 120, 5000) / 8, undefined, {
            signal,
          });
          await emit(from.map((v, j) => Math.round(v + ((xy[j] - v) * i) / 8)));
        }
      } finally {
        await emit(xy, 1);
      }
      break;
    }
    default: {
      const button =
        p.action === "right_click" ? 2 : p.action === "middle_click" ? 3 : 1;
      const n =
        p.action === "double_click" ? 2 : p.action === "triple_click" ? 3 : 1;
      for (let i = 0; i < n; i++) {
        signal?.throwIfAborted();
        await emit(xy, button, 1);
        await emit(xy, button);
        if (i + 1 < n) await delay(45);
      }
    }
  }
  return JSON.stringify({
    ok: true,
    effect: "unverifiable",
    details: { route: "wayland", deliveryMode: "foreground" },
  });
}
import { BrowserSession } from "./browser.mjs";
import { createRequire } from "node:module";
import { realpathSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { connect } from "node:net";

function inSession() {
  const { DISPLAY, WAYLAND_DISPLAY, ONEFRAME_DISPLAY, ONEFRAME_CONTROL } =
    process.env;
  return Boolean(
    ONEFRAME_CONTROL &&
    ONEFRAME_DISPLAY &&
    (DISPLAY || WAYLAND_DISPLAY) === ONEFRAME_DISPLAY,
  );
}

function desktopState(id) {
  return new Promise((ok, fail) => {
    const data = Buffer.alloc(
      Array.isArray(id) ? 21 : id === undefined ? 1 : 5,
    );
    data.write(id === undefined ? "i" : "f");
    if (Array.isArray(id)) {
      data.write("m");
      id.forEach((v, i) => data.writeInt32BE(v, 1 + 4 * i));
    } else if (id !== undefined) data.writeUInt32BE(id, 1);
    const socket = connect(process.env.ONEFRAME_CONTROL, () =>
      socket.write(data),
    );
    socket.setTimeout(2000, () =>
      socket.destroy(new Error("Desktop state timed out")),
    );
    let response = "";
    socket.setEncoding("utf8");
    socket.on("data", (chunk) => (response += chunk));
    socket.once("error", fail);
    socket.once("end", () => {
      try {
        ok(JSON.parse(response));
      } catch (e) {
        fail(e);
      }
    });
  });
}

function acquire(observe) {
  const { DISPLAY, ONEFRAME_CONTROL } = process.env;
  if (!inSession())
    throw new Error("Run the OpenClaw host under oneframe-desktop");
  return new Promise((ok, fail) => {
    const socket = connect(ONEFRAME_CONTROL, () =>
      socket.write(observe && DISPLAY ? "p" : "a"),
    );
    socket.setTimeout(2000, () =>
      socket.destroy(new Error("One Frame timeout")),
    );
    socket.once("error", fail);
    socket.once("close", () => fail(new Error("One Frame session closed")));
    socket.once("data", (data) => {
      if (data.toString() === "1") {
        socket.setTimeout(0);
        ok(socket);
        return;
      }
      fail(
        new Error(
          data.toString() === "H"
            ? "Human has control"
            : "Invalid One Frame response",
        ),
      );
      socket.destroy();
    });
  });
}

export default {
  id: "oneframe",
  name: "One Frame",
  register(api) {
    // Use the host installation's own CUA implementation, policies and artifact checks.
    if (!inSession()) {
      api.logger.warn("One Frame is inactive outside oneframe-desktop");
      return;
    }
    const host = createRequire(realpathSync(process.argv[1]));
    const sdk = host.resolve("openclaw/plugin-sdk/computer-use");
    const cua = host(
      resolve(dirname(sdk), "../extensions/cua-computer/index.js"),
    ).default;
    const { parseComputerActParamsJSON } = host(sdk);
    const path = api.pluginConfig?.isolatedChromium;
    const browser = path && new BrowserSession(path, createRequire(sdk));
    let screen, observation;
    const views = new Map();
    function forget(executionId) {
      if (!executionId || screen?.executionId === executionId)
        screen = undefined;
      if (!executionId || observation?.executionId === executionId)
        observation = undefined;
      for (const [ref, item] of views)
        if (!executionId || item.executionId === executionId) views.delete(ref);
    }
    let pending = Promise.resolve();
    function serialize(task) {
      const result = pending.then(task);
      pending = result.catch(() => {});
      return result;
    }
    cua.register({
      id: api.id,
      config: api.config,
      pluginConfig: {},
      logger: api.logger,
      registerNodeInvokePolicy: (policy) =>
        api.registerNodeInvokePolicy(policy),
      registerNodeHostCommand(command) {
        api.registerNodeHostCommand({
          ...command,
          async onDisconnect(...args) {
            forget();
            await serialize(() => browser?.close());
            await command.onDisconnect?.(...args);
          },
          isAvailable: (...args) =>
            Boolean(inSession() && command.isAvailable(...args)),
          async handle(params, ...rest) {
            const { action, executionId } = JSON.parse(params || "{}");
            if (action === "__close_execution") forget(executionId);
            if (browser && action === "__close_execution") {
              await serialize(async () => {
                if (browser.owner === executionId) await browser.close();
              });
            }
            if (action === "__close_execution")
              return command.handle(params, ...rest);
            const lease = await acquire(
              command.command === "screen.snapshot" ||
                [
                  "screenshot",
                  "get_window_state",
                  "zoom",
                  "get_browser_state",
                ].includes(action),
            );
            try {
              if (
                browser &&
                (action === "get_browser_state" ||
                  action?.startsWith("browser_"))
              ) {
                return await serialize(async () => {
                  const input = parseComputerActParamsJSON(params);
                  // The stock provider still owns admission and the execution lease.
                  const result = await command.handle(
                    JSON.stringify({
                      action: "list_windows",
                      executionId,
                    }),
                    ...rest,
                  );
                  const signal = rest[1]?.signal;
                  const abort = () => {
                    void browser.close().catch(() => {});
                  };
                  signal?.throwIfAborted();
                  signal?.addEventListener("abort", abort, { once: true });
                  try {
                    const reply = await browser.call(
                      { ...input, executionId },
                      JSON.parse(result).details.windows,
                    );
                    signal?.throwIfAborted();
                    return reply;
                  } finally {
                    signal?.removeEventListener("abort", abort);
                    if (signal?.aborted) await browser.close();
                  }
                });
              }
              if (
                !process.env.DISPLAY &&
                command.command === "screen.snapshot"
              ) {
                const result = await command.handle(params, ...rest);
                const frame = JSON.parse(result);
                screen = {
                  executionId,
                  width: frame.width,
                  id: frame.displayFrameId,
                };
                return result;
              }
              if (!process.env.DISPLAY && action === "get_window_state") {
                const p = parseComputerActParamsJSON(params);
                const result = JSON.parse(
                  await command.handle(params, ...rest),
                );
                const target = views.get(p.windowRef);
                if (
                  p.includeScreenshot !== false &&
                  target?.executionId === executionId &&
                  result.observation
                ) {
                  const view = (await desktopState()).views.find(
                    (v) => v.id === target.id,
                  );
                  if (!view?.identifier)
                    throw Error("Missing Wayland window capture source");
                  const image = png(
                    (
                      await run(
                        "grim",
                        ["-T", view.identifier, "-"],
                        imageOptions,
                      )
                    ).stdout,
                  );
                  Object.assign(result.observation, image);
                  observation = {
                    executionId,
                    id: result.observation.observationId,
                    windowRef: p.windowRef,
                    view: view.id,
                    image,
                    dx: 0,
                    dy: 0,
                  };
                }
                return JSON.stringify(result);
              }
              if (
                !process.env.DISPLAY &&
                (pointerActions.has(action) ||
                  action === "zoom" ||
                  action === "get_cursor_position")
              ) {
                return await serialize(async () => {
                  const p = parseComputerActParamsJSON(params);
                  await command.handle(
                    JSON.stringify({ action: "list_windows", executionId }),
                    ...rest,
                  );
                  if (action === "get_cursor_position") {
                    const { x, y } = await desktopState();
                    return JSON.stringify({
                      ok: true,
                      details: { x, y, source: "compositor" },
                    });
                  }
                  if (action === "zoom") {
                    if (
                      !observation ||
                      observation.id !== p.observationId ||
                      observation.windowRef !== p.windowRef ||
                      observation.executionId !== executionId
                    )
                      throw Error("Refresh the window observation");
                    const image = await crop(observation.image, p);
                    observation = {
                      ...observation,
                      image,
                      dx: observation.dx + Math.round(p.x1),
                      dy: observation.dy + Math.round(p.y1),
                      id: randomUUID(),
                    };
                    return JSON.stringify({
                      ok: true,
                      observation: {
                        kind: "window",
                        observationId: observation.id,
                        ...image,
                      },
                    });
                  }
                  return pointer(
                    { ...p, executionId },
                    screen,
                    observation,
                    rest[1]?.signal,
                  );
                });
              }
              if (!process.env.DISPLAY && action === "list_windows") {
                const result = await command.handle(params, ...rest);
                const state = await desktopState();
                for (const w of JSON.parse(result).details.windows) {
                  const matches = state.views.filter((v) => {
                    const title = Buffer.from(v.titleHex, "hex").toString();
                    return (
                      w.title === title ||
                      w.title === title + " [" + w.appName + "]"
                    );
                  });
                  views.delete(w.windowRef);
                  if (matches.length === 1)
                    views.set(w.windowRef, { id: matches[0].id, executionId });
                  if (views.size > 2048)
                    views.delete(views.keys().next().value);
                }
                return result;
              }
              if (!process.env.DISPLAY && action === "bring_to_front") {
                const { windowRef } = parseComputerActParamsJSON(params);
                const target = views.get(windowRef);
                if (!target || target.executionId !== executionId)
                  throw Error("Stale or ambiguous Wayland window");
                const result = await command.handle(params, ...rest);
                rest[1]?.signal?.throwIfAborted();
                if (
                  !(await desktopState(target.id)).views.some(
                    (v) => v.active && v.id === target.id,
                  )
                )
                  throw Error("Window closed");
                return result;
              }
              return await command.handle(params, ...rest);
            } finally {
              lease.destroy();
            }
          },
        });
      },
    });
  },
};
