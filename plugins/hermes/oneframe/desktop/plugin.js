// Unbundled Hermes Desktop SDK entry. Every request goes through the active profile.
import * as sdk from "@hermes/plugin-sdk";
import { createElement as h, useEffect, useRef, useState } from "react";

const path = "/oneframe";
const accent = "#24837b";
const border = "1px solid var(--ui-border, #878580)";
const muted = "var(--ui-text-secondary, currentColor)";
const row = { display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" };
const button = {
  background: "transparent",
  color: "inherit",
  padding: "8px 11px",
  fontSize: 12,
  fontWeight: 550,
  cursor: "pointer",
  borderRadius: 7,
  border,
};
const special = new Set([
  "Enter",
  "Tab",
  "Escape",
  "Backspace",
  "Delete",
  "Home",
  "End",
  "ArrowLeft",
  "ArrowRight",
  "ArrowUp",
  "ArrowDown",
  "PageUp",
  "PageDown",
]);

function Screen({ rest }) {
  const [view, update] = useState({ mode: "agent", status: "Connecting…" });
  const root = useRef(null);
  const box = useRef(null);
  const actions = useRef(null);
  useEffect(() => {
    let closed = false,
      token = "",
      session = "",
      serial = -1,
      mode = "agent";
    let timer,
      pending = Promise.resolve(),
      generation = 0,
      move = null;
    const post = async (body) => {
      const result = await rest("/screen", {
        method: "POST",
        body,
        timeoutMs: 4500,
      });
      if (!result || result.error)
        throw Error(result?.error || "No response from desktop");
      return result;
    };
    function schedule(delay) {
      clearTimeout(timer);
      if (!closed && !document.hidden) timer = setTimeout(tick, delay);
    }
    function release() {
      if (!token) return;
      const old = token;
      token = "";
      post({ op: "release", token: old, session }).catch(() => {});
    }
    function reset(next, message) {
      generation++;
      move = null;
      clearTimeout(timer);
      release();
      mode = next;
      serial = -1;
      if (!closed) {
        update({ mode, status: message || "Connecting…" });
        schedule(message ? 2200 : 0);
      }
    }
    function fail(error) {
      reset("agent", error.message || "Connection interrupted");
    }
    async function tick() {
      const current = generation;
      if (closed || document.hidden) return;
      try {
        const agent = mode === "agent";
        const result = await post({
          op: agent ? "agent" : "live",
          session,
          token,
          serial,
        });
        if (closed || current !== generation) return;
        const unchanged =
          agent && serial === result.serial && session === result.session;
        session = result.session;
        serial = result.serial ?? -1;
        if (!unchanged) {
          const status = agent
            ? result.frame
              ? "Captured " + new Date(result.seen * 1000).toLocaleTimeString()
              : "Waiting for an agent screenshot"
            : mode === "control"
              ? "You have control"
              : "Live · Read only";
          update({
            mode,
            status,
            frame: result.frame,
            width: result.width,
            height: result.height,
            ready: true,
          });
          if (
            mode === "control" &&
            !box.current?.hasAttribute("data-focused")
          ) {
            requestAnimationFrame(() => {
              if (current === generation && box.current) {
                box.current.focus();
                box.current.dataset.focused = "true";
              }
            });
          }
        }
        schedule(agent ? 900 : 125);
      } catch (e) {
        if (current === generation) fail(e);
      }
    }
    async function take() {
      if (!session || token || mode === "pending") return;
      clearTimeout(timer);
      const current = ++generation;
      mode = "pending";
      update({ mode, status: "Requesting control…" });
      try {
        const result = await post({ op: "take", session });
        if (closed || current !== generation) {
          post({
            op: "release",
            token: result.token,
            session: result.session,
          }).catch(() => {});
          return;
        }
        token = result.token;
        mode = "control";
        schedule(0);
      } catch (e) {
        if (current === generation) fail(e);
      }
    }
    function send(event) {
      if (!token || mode !== "control") return;
      if (event.kind === "move" && move) {
        Object.assign(move, event);
        return;
      }
      move = event.kind === "move" ? event : null;
      const current = generation;
      pending = pending
        .then(() => {
          if (closed || current !== generation) return;
          if (move === event) move = null;
          return post({ op: "input", token, session, event });
        })
        .catch((e) => {
          if (current === generation) fail(e);
        });
    }
    function visibility() {
      reset("agent");
    }
    actions.current = { send, take, reset };
    const observer = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting && mode !== "agent") reset("agent");
    });
    observer.observe(root.current);
    document.addEventListener("visibilitychange", visibility);
    schedule(0);
    return () => {
      closed = true;
      observer.disconnect();
      document.removeEventListener("visibilitychange", visibility);
      reset("agent");
    };
  }, [rest]);

  const control = view.mode === "control";
  function pointer(e, kind) {
    if (!control) return;
    e.preventDefault();
    const img = e.currentTarget;
    const bounds = img.getBoundingClientRect();
    if (kind === "down") {
      img.focus();
      img.setPointerCapture(e.pointerId);
    }
    const at = (p, size) =>
      Math.max(0, Math.min(size - 1, Math.floor(p * size)));
    actions.current.send({
      kind,
      x: at((e.clientX - bounds.left) / bounds.width, view.width),
      y: at((e.clientY - bounds.top) / bounds.height, view.height),
      button: [1, 3, 2][e.button],
      delta: Math.sign(e.deltaY),
    });
  }
  function key(e) {
    if (
      !control ||
      e.isComposing ||
      (!special.has(e.key) && Array.from(e.key).length !== 1)
    )
      return;
    e.preventDefault();
    e.stopPropagation();
    const mods = ["ctrl", "alt", "meta", "shift"].filter((m) => e[m + "Key"]);
    if (mods.length === 1 && mods[0] === "shift" && !special.has(e.key))
      mods.pop();
    actions.current.send({ kind: "key", key: e.key, mods });
  }
  function tab(label, mode) {
    const active = view.mode === mode;
    return h(
      "button",
      {
        style: {
          ...button,
          ...(active
            ? { borderColor: accent, boxShadow: "inset 0 -2px " + accent }
            : {}),
        },
        "aria-pressed": active,
        disabled: !view.ready || control,
        onClick: () => actions.current.reset(mode),
      },
      label,
    );
  }
  return h(
    "section",
    {
      ref: root,
      style: {
        display: "flex",
        flexDirection: "column",
        height: "100%",
        padding: 16,
        gap: 14,
        minHeight: 240,
      },
    },
    h(
      "header",
      { style: row },
      h("strong", { style: { fontSize: 16 } }, "One Frame"),
      h(
        "span",
        { role: "status", style: { color: muted, fontSize: 12 } },
        view.status,
      ),
    ),
    h(
      "div",
      { style: row },
      tab("Agent View", "agent"),
      tab("Live Preview", "live"),
      h(
        "button",
        {
          disabled: !view.ready,
          style: {
            ...button,
            marginLeft: "auto",
            background: control ? "#af3029" : accent,
            color: "#fffcf0",
            border: "none",
            opacity: view.ready ? 1 : 0.6,
          },
          onClick: () =>
            control ? actions.current.reset("agent") : actions.current.take(),
        },
        control ? "Hand Back" : "Take Over",
      ),
    ),
    h(
      "div",
      {
        style: {
          flex: 1,
          minHeight: 120,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          border: control ? "2px solid #e8705f" : border,
          borderRadius: 10,
          overflow: "hidden",
          background: "#100f0f",
        },
      },
      view.frame
        ? h("img", {
            ref: box,
            src: view.frame,
            alt: "One Frame desktop",
            draggable: false,
            style: {
              maxWidth: "100%",
              maxHeight: "100%",
              width: "auto",
              height: "auto",
              touchAction: control ? "none" : "auto",
              cursor: control ? "crosshair" : "default",
            },
            tabIndex: control ? 0 : -1,
            onContextMenu: (e) => e.preventDefault(),
            onKeyDown: key,
            onPointerDown: (e) => pointer(e, "down"),
            onPointerUp: (e) => pointer(e, "up"),
            onPointerMove: (e) => pointer(e, "move"),
            onPointerCancel: () => control && actions.current.reset("agent"),
            onWheel: (e) => pointer(e, "wheel"),
          })
        : h(
            "span",
            { style: { color: "#cecdc3", padding: 20, fontSize: 13 } },
            view.status,
          ),
    ),
    h(
      "footer",
      { style: { color: muted, fontSize: 12, lineHeight: 1.5 } },
      control
        ? "Click the screen to send keys. Agent screenshots and input are paused."
        : view.mode === "live"
          ? "Preview requests new frames. Return to Agent View to stop rendering."
          : "The last screenshot requested by the agent. Viewing it requests no new frames.",
    ),
  );
}

export default {
  id: "oneframe",
  name: "One Frame",
  defaultEnabled: false,
  register(ctx) {
    const rest = (url, opts) => ctx.rest(url, opts);
    const render = () => h(Screen, { rest });
    ctx.register({
      id: "pane",
      title: "One Frame",
      area: sdk.PANES_AREA || "panes",
      data: { placement: "right", width: "520px" },
      render,
    });
    ctx.register({
      id: "page",
      title: "One Frame",
      area: sdk.ROUTES_AREA || "routes",
      data: { path },
      render,
    });
    ctx.register({
      id: "nav",
      title: "One Frame",
      area: sdk.SIDEBAR_NAV_AREA || "sidebar.nav",
      data: { path, label: "One Frame", codicon: "device-desktop" },
    });
  },
};
