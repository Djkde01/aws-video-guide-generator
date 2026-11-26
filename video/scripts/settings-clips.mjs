// Renders one short silent MP4 per scene of the settings fixture, so a person can judge how each
// setting moves, and prints the render time per frame, the cost a Render chunk pays for scenes.
// Usage: pnpm --filter video run clips:settings [output folder]
import { mkdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, selectComposition } from "@remotion/renderer";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const props = JSON.parse(readFileSync(join(root, "fixtures/settings.props.json"), "utf8"));
const output = resolve(process.argv[2] ?? join(root, "../.dwp/plans/PLAN_003_scenario_and_demo_polish/analysis_results/settings/clips"));

mkdirSync(output, { recursive: true });
const serveUrl = await bundle({ entryPoint: join(root, "src/index.ts"), publicDir: join(root, "public") });
const composition = await selectComposition({ serveUrl, id: "Video", inputProps: props });
let seconds = 0;
let frames = 0;
for (const shot of props.shots) {
  const started = Date.now();
  await renderMedia({
    composition,
    serveUrl,
    codec: "h264",
    inputProps: props,
    frameRange: [shot.from, shot.from + shot.frames - 1],
    outputLocation: join(output, `${shot.scene.setting}.mp4`),
  });
  seconds += (Date.now() - started) / 1000;
  frames += shot.frames;
  console.log(join(output, `${shot.scene.setting}.mp4`));
}
console.log(`OK: ${frames} scene frames in ${seconds.toFixed(1)} s, ${(seconds / frames).toFixed(3)} s a frame`);
