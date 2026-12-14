import { readFileSync, realpathSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";

function metadata(root, file = "package.json") {
  return JSON.parse(readFileSync(resolve(root, file), "utf8"));
}

// OpenClaw exports registration and parsers, but no factory for the bundled
// provider. Resolve only the host distribution's own, matching CUA extension.
export function loadHost(entry = process.argv[1]) {
  const host = createRequire(realpathSync(entry));
  const sdk = host.resolve("openclaw/plugin-sdk/computer-use");
  const { parseComputerActParamsJSON } = host(sdk);
  const dist = resolve(dirname(sdk), "..");
  const root = resolve(dist, "extensions/cua-computer");
  let cua;
  try {
    const pkg = metadata(resolve(dist, ".."));
    const ext = metadata(root);
    const manifest = metadata(root, "openclaw.plugin.json");
    const build = ext.openclaw?.build;
    if (
      pkg.name !== "openclaw" ||
      ext.name !== "@openclaw/cua-computer" ||
      manifest.id !== "cua-computer" ||
      !build?.bundledDist ||
      !pkg.version ||
      build.openclawVersion !== pkg.version ||
      typeof parseComputerActParamsJSON !== "function"
    ) throw Error("Mismatched OpenClaw distribution or CUA extension");
    const files = ext.openclaw.extensions;
    if (!Array.isArray(files) || files.length !== 1 || typeof files[0] !== "string")
      throw Error("Expected one bundled CUA entry");
    const file = realpathSync(resolve(root, files[0]));
    if (dirname(file) !== root) throw Error("Invalid bundled CUA path");
    cua = host(file).default;
    if (cua?.id !== manifest.id || typeof cua.register !== "function")
      throw Error("Unsupported CUA registration contract");
  } catch (cause) {
    throw Error("One Frame needs the matching bundled cua-computer extension. " +
      "Use the same OpenClaw distribution for the CLI and worker. " + cause.message, { cause });
  }
  return { cua, parseComputerActParamsJSON, requireFromHost: createRequire(sdk) };
}
