// Renders PNG stills of every setting so a person can judge how each looks and moves:
// <setting>-<n>.png are three frames across the settings fixture's scene (its start, middle and end),
// props/<setting>-<n>-<k>.png shows every prop of the catalog in its k-th state, a few at a time,
// labelled with its id and state, once they have all arrived.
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
// Frames into a prop sheet's shot, past the props' arrival, and the shares of a fixture scene to show.
const SETTLED = 120;
const ACROSS = [0.12, 0.5, 0.9];
const PER_SCENE = catalog.limits.props_per_scene;

// The fixture's scenes, then one scene per group of props and state.
const stills = fixture.shots.map((shot) => ({ name: shot.scene.setting, scene: shot.scene, frames: shot.frames, at: ACROSS }));
for (const setting of catalog.settings) {
  for (let first = 0; first < setting.props.length; first += PER_SCENE) {
    const group = setting.props.slice(first, first + PER_SCENE);
    const states = Math.max(...group.map((prop) => prop.states.length));
    for (let index = 0; index < states; index += 1) {
      const props = group.map((prop) => {
        const state = prop.states[Math.min(index, prop.states.length - 1)];
        return { id: prop.id, state, label: `${prop.id}: ${state}` };
      });
      const scene = { protagonist: "female", companion: "", mood: "neutral", panel: null, setting: setting.id, props };
      stills.push({ name: `props/${setting.id}-${first / PER_SCENE + 1}-${index + 1}`, scene, frames: 150, at: [SETTLED / 150] });
    }
  }
}

let from = 0;
const shots = stills.map((still) => {
  const shot = { kind: "scene", from, frames: still.frames, scene: still.scene };
  from += still.frames;
  return shot;
});
const props = { ...fixture, durationInFrames: from, shots };
mkdirSync(join(output, "props"), { recursive: true });
const serveUrl = await bundle({ entryPoint: join(root, "src/index.ts"), publicDir: join(root, "public") });
const composition = await selectComposition({ serveUrl, id: "Video", inputProps: props });
for (const [n, still] of stills.entries()) {
  for (const [k, share] of still.at.entries()) {
    const file = join(output, still.at.length > 1 ? `${still.name}-${k + 1}.png` : `${still.name}.png`);
    await renderStill({ composition, serveUrl, inputProps: props, frame: shots[n].from + Math.round(share * still.frames), output: file });
    console.log(file);
  }
}
