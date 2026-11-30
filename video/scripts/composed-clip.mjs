// Renders the composed-scene fixture (fixtures/composed.props.json): layout-<n>.png at the last third of
// each shot, composed-montage.png with the eight, and composed.mp4 playing them in order, focus-8.png with the
// three-column shot mid-way, then prints
// the render time per frame. With --stills, only the stills and the montage.
// Usage: pnpm --filter video exec node scripts/composed-clip.mjs [output folder] [--stills]
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, renderStill, selectComposition } from "@remotion/renderer";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const props = JSON.parse(readFileSync(join(root, "fixtures/composed.props.json"), "utf8"));
const args = process.argv.slice(2);
const output = resolve(args.find((arg) => !arg.startsWith("--")) ?? join(root, "../tmp/composed"));

mkdirSync(output, { recursive: true });
const serveUrl = await bundle({ entryPoint: join(root, "src/index.ts"), publicDir: join(root, "public") });
const composition = await selectComposition({ serveUrl, id: "Video", inputProps: props });
const stills = [];
for (const [n, shot] of props.shots.entries()) {
  const file = join(output, `layout-${n + 1}.png`);
  await renderStill({ composition, serveUrl, inputProps: props, frame: shot.from + Math.round(shot.frames * 0.8), output: file });
  console.log(file);
  stills.push(file);
}
// The three-column shot mid-way, while its last panel still waits dimmed and gray.
const last = props.shots.at(-1);
await renderStill({ composition, serveUrl, inputProps: props, frame: last.from + Math.round(last.frames * 0.5), output: join(output, "focus-8.png") });
console.log(join(output, "focus-8.png"));
const tiles = stills.map((_, n) => `[${n}:v]scale=960:540[s${n}]`).join(";");
const layout = stills.map((_, n) => `${(n % 3) * 960}_${Math.floor(n / 3) * 540}`).join("|");
execFileSync("ffmpeg", ["-nostdin", "-v", "error", "-y", ...stills.flatMap((still) => ["-i", still]), "-filter_complex", `${tiles};${stills.map((_, n) => `[s${n}]`).join("")}xstack=inputs=${stills.length}:layout=${layout}:fill=black`, join(output, "composed-montage.png")]);
console.log(join(output, "composed-montage.png"));
if (!args.includes("--stills")) {
  const started = Date.now();
  await renderMedia({ composition, serveUrl, codec: "h264", inputProps: props, outputLocation: join(output, "composed.mp4") });
  const seconds = (Date.now() - started) / 1000;
  console.log(`${join(output, "composed.mp4")}: ${props.durationInFrames} frames in ${seconds.toFixed(1)} s, ${(seconds / props.durationInFrames).toFixed(3)} s per frame`);
}
