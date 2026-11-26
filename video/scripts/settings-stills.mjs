// Renders PNG stills of every setting so a person can judge how each looks: <setting>.png is the
// settings fixture's scene, and props/<setting>-<n>-<state>.png shows every prop of the catalog in
// each of its states, a few at a time, labelled with its id. Each still is taken once the props are in.
// Usage: pnpm --filter video run stills:settings [output folder]
import { mkdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderStill, selectComposition } from "@remotion/renderer";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const read = (file) => JSON.parse(readFileSync(join(root, file), "utf8"));
const fixture = read("fixtures/settings.props.json");
const catalog = read("src/settings.json");
const output = resolve(process.argv[2] ?? join(root, "../.dwp/plans/PLAN_003_scenario_and_demo_polish/analysis_results/settings"));
// Frames into each shot, past the props' entrance and the shot's fade in.
const SETTLED = 60;
const PER_SCENE = catalog.limits.props_per_scene;

// The fixture's scenes, then one scene per group of props and state.
const stills = fixture.shots.map((shot) => ({ name: shot.scene.setting, scene: shot.scene }));
for (const setting of catalog.settings) {
  for (let first = 0; first < setting.props.length; first += PER_SCENE) {
    const group = setting.props.slice(first, first + PER_SCENE);
    for (const index of [0, 1]) {
      const props = group.map((prop) => ({ id: prop.id, state: prop.states[index], label: `${prop.id}: ${prop.states[index]}` }));
      const scene = { protagonist: "female", companion: "", mood: "neutral", panel: null, setting: setting.id, props };
      stills.push({ name: `props/${setting.id}-${first / PER_SCENE + 1}-${index ? "second" : "first"}`, scene });
    }
  }
}

const frames = 90;
const props = {
  ...fixture,
  durationInFrames: frames * stills.length,
  shots: stills.map((still, n) => ({ kind: "scene", from: n * frames, frames, scene: still.scene })),
};
mkdirSync(join(output, "props"), { recursive: true });
const serveUrl = await bundle({ entryPoint: join(root, "src/index.ts"), publicDir: join(root, "public") });
const composition = await selectComposition({ serveUrl, id: "Video", inputProps: props });
for (const [n, still] of stills.entries()) {
  const file = join(output, `${still.name}.png`);
  await renderStill({ composition, serveUrl, inputProps: props, frame: n * frames + SETTLED, output: file });
  console.log(file);
}
