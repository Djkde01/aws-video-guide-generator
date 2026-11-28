// Renders consecutive scenes of the real lab run (fixtures/motion.props.json) so a person can judge
// whether neighbours differ while the setting stays the same: scene-<n>.png at each scene's middle
// frame, montage.png with them in order, and strip.mp4 playing them one after another. The first
// scene of the fixture is only there to be the one before the second, so it is not drawn.
// Usage: pnpm --filter video exec node scripts/scene-strip.mjs [output folder]
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, renderStill, selectComposition } from "@remotion/renderer";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const props = JSON.parse(readFileSync(join(root, "fixtures/motion.props.json"), "utf8"));
const output = resolve(process.argv[2] ?? join(root, "../.dwp/plans/PLAN_004_review_feedback_and_close/analysis_results/scenes"));
const shown = props.shots.slice(1);

mkdirSync(output, { recursive: true });
const serveUrl = await bundle({ entryPoint: join(root, "src/index.ts"), publicDir: join(root, "public") });
const composition = await selectComposition({ serveUrl, id: "Video", inputProps: props });
const stills = [];
for (const [n, shot] of shown.entries()) {
  const file = join(output, `scene-${n + 2}.png`);
  await renderStill({ composition, serveUrl, inputProps: props, frame: shot.from + Math.round(shot.frames / 2), output: file });
  stills.push(file);
  console.log(file);
}
const montage = join(output, "montage.png");
const inputs = stills.flatMap((file) => ["-i", file]);
const tiles = stills.map((_, n) => `[${n}:v]scale=960:540[s${n}]`).join(";");
const layout = stills.map((_, n) => `${(n % 3) * 960}_${Math.floor(n / 3) * 540}`).join("|");
execFileSync("ffmpeg", ["-nostdin", "-v", "error", "-y", ...inputs, "-filter_complex", `${tiles};${stills.map((_, n) => `[s${n}]`).join("")}xstack=inputs=${stills.length}:layout=${layout}`, montage]);
console.log(montage);

const first = shown[0].from;
const last = shown.at(-1).from + shown.at(-1).frames - 1;
const started = Date.now();
await renderMedia({ composition, serveUrl, codec: "h264", inputProps: props, frameRange: [first, last], outputLocation: join(output, "strip.mp4") });
const seconds = (Date.now() - started) / 1000;
const frames = last - first + 1;
console.log(join(output, "strip.mp4"));
console.log(`OK: ${frames} scene frames in ${seconds.toFixed(1)} s, ${(seconds / frames).toFixed(3)} s a frame`);
