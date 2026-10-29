// Offline helper for test_backend.py::test_ig_main_page_inline_media.
// Feeds a saved Instagram post page (or just its inline JSON script block)
// through the same parser the sidecar uses and prints the recovered media
// node as JSON.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const [file] = process.argv.slice(2);

// the vendored cobalt tree is ESM scoped by cobalt/api/package.json, so this
// must be run with cwd=backend/cobalt/api (see the test) — node refuses to
// resolve it without a package root.
const { parseInlinePolarisMedia } = await import(
    pathToFileURL(join(here, "cobalt/api/src/processing/services/instagram.js")).href
);

const html = readFileSync(file, "utf8");
const node = parseInlinePolarisMedia(html);
process.stdout.write(JSON.stringify(node === undefined ? null : node));
