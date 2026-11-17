// Runs once while video/Dockerfile builds the image: bundles the composition into site/
// and downloads the Chrome Headless Shell that Remotion pins, so a render never downloads either.
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { ensureBrowser } from "@remotion/renderer";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
await bundle({ entryPoint: join(root, "src/index.ts"), outDir: join(root, "site"), publicDir: join(root, "public") });
const browser = await ensureBrowser();
console.log(`Bundled the composition and installed ${browser.type} at ${browser.path}`);
