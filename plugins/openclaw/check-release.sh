#!/usr/bin/env bash
# Build the public archive and inspect the upload plan. Never upload.
set -euo pipefail
cd "$(dirname "$0")"
root=$(git rev-parse --show-toplevel)
sha=$(git rev-parse HEAD)
if [[ -n $(git -C "$root" status --porcelain --untracked-files=normal) ]]; then
    echo "Uncommitted changes. Using a placeholder SHA for local validation only." >&2
    sha=0000000000000000000000000000000000000000
fi
out=$(mktemp -d)
archive="$out/$(npm pack --silent --ignore-scripts --pack-destination "$out")"
tar -xOzf "$archive" package/LICENSE | cmp "$root/LICENSE" -
tar -tzf "$archive" >"$out/files"
node --input-type=module - "$out/files" <<'JS'
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
const read = file => JSON.parse(readFileSync(file, "utf8"));
const pkg = read("package.json");
const manifest = read("openclaw.plugin.json");
const files = readFileSync(process.argv[2], "utf8").trim().split("\n");
assert.deepEqual(files.sort(), ["LICENSE", "README.md", "package.json", "openclaw.plugin.json",
  "browser.mjs", "plugin.mjs", "host.mjs", "index.ts"].map(f => "package/" + f).sort());
assert.equal(pkg.private, undefined);
assert.equal(pkg.license, "MIT");
assert.equal(pkg.name.split("/").at(-1), manifest.id);
assert.equal(pkg.version, manifest.version);
assert.equal(pkg.openclaw.install.clawhubSpec, "clawhub:" + pkg.name);
assert.equal(pkg.openclaw.build.openclawVersion, pkg.peerDependencies.openclaw);
assert.equal(pkg.openclaw.compat.pluginApi, pkg.peerDependencies.openclaw);
assert.deepEqual(pkg.openclaw.extensions, ["./plugin.mjs"]);
assert.equal((await import("./plugin.mjs")).default.id, manifest.id);
JS
clawhub package publish "$archive" --dry-run --json \
    --owner t520z520 --source-repo t520z520/oneframe --source-commit "$sha" --source-path plugins/openclaw
echo "Archive: $archive"
