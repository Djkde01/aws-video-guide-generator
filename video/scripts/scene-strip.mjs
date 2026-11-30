// Renders consecutive scenes of the real lab run (fixtures/motion.props.json) so a person can judge
// whether neighbours differ while the setting stays the same: scene-<n>.png at each scene's middle
// frame, montage.png with them in order, strip.mp4 playing them one after another, and transition.png:
// frames across the start of the second scene, where the coil stays, the power supply leaves and the
// tank comes in; setting-<id>.png has each setting with every place filled, and settings-montage.png all
// six; companion-<id>.png has each setting with a companion and three props, companions-montage.png all
// six, and puzzled-montage.png the same scenes with both figures puzzled. The first scene of the
// fixture is only there to be the one before the second.
// Usage: pnpm --filter video exec node scripts/scene-strip.mjs [output folder]
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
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
const still = async (frame, file) => {
  await renderStill({ composition, serveUrl, inputProps: props, frame, output: file });
  console.log(file);
  return file;
};
/** Tiles stills three to a row at half size into one sheet. */
const sheet = (stills, file) => {
  const inputs = stills.flatMap((still) => ["-i", still]);
  const tiles = stills.map((_, n) => `[${n}:v]scale=960:540[s${n}]`).join(";");
  const layout = stills.map((_, n) => `${(n % 3) * 960}_${Math.floor(n / 3) * 540}`).join("|");
  execFileSync("ffmpeg", ["-nostdin", "-v", "error", "-y", ...inputs, "-filter_complex", `${tiles};${stills.map((_, n) => `[s${n}]`).join("")}xstack=inputs=${stills.length}:layout=${layout}`, file]);
  console.log(file);
};

const stills = [];
for (const [n, shot] of shown.entries()) stills.push(await still(shot.from + Math.round(shot.frames / 2), join(output, `scene-${n + 2}.png`)));
sheet(stills, join(output, "montage.png"));
// Frames into the second scene: past the fade from the first, the leaving, the coming in, and settled.
const work = mkdtempSync(join(tmpdir(), "scene-transition-"));
const across = [13, 17, 21, 26, 32, 50];
const frames = [];
for (const frame of across) frames.push(await still(shown[0].from + frame, join(work, `frame-${frame}.png`)));
sheet(frames, join(output, "transition.png"));
rmSync(work, { recursive: true, force: true });

// Every setting with all its places filled, glowing and longest-labelled, at the far end of the drift.
const settingsUrl = await bundle({ entryPoint: join(root, "scripts/settings-entry.tsx"), publicDir: join(root, "public") });
const settings = [];
for (const { id } of JSON.parse(readFileSync(join(root, "src/settings.json"), "utf8")).settings) {
  const sheetOf = await selectComposition({ serveUrl: settingsUrl, id: `setting-${id}` });
  const file = join(output, `setting-${id}.png`);
  await renderStill({ composition: sheetOf, serveUrl: settingsUrl, frame: 0, output: file });
  console.log(file);
  settings.push(file);
}
sheet(settings, join(output, "settings-montage.png"));

// One scene per setting with a companion and three props, one of each kind the setting has first.
const catalog = JSON.parse(readFileSync(join(root, "src/settings.json"), "utf8"));
const SHOT = 120;
const pick = (setting) => {
  const firsts = [...new Set(setting.props.map((prop) => prop.placement))].map((kind) => setting.props.find((prop) => prop.placement === kind));
  return [...firsts, ...setting.props.filter((prop) => !firsts.includes(prop))].slice(0, 3);
};
/** One scene per setting, in this mood, rendered at its middle frame to <folder>/<name>-<setting>.png. */
const perSetting = async (folder, name, mood) => {
  const shots = catalog.settings.map((setting, n) => ({
    kind: "scene",
    from: n * SHOT,
    frames: SHOT,
    scene: { setting: setting.id, protagonist: "female", companion: "male", mood, panel: null, props: pick(setting).map((prop) => ({ id: prop.id, state: prop.states[1], label: "Etiqueta de veinticuatro" })) },
  }));
  const value = { ...props, durationInFrames: shots.length * SHOT, shots, audio: [] };
  const of = await selectComposition({ serveUrl, id: "Video", inputProps: value });
  const files = [];
  for (const shot of shots) {
    const file = join(folder, `${name}-${shot.scene.setting}.png`);
    await renderStill({ composition: of, serveUrl, inputProps: value, frame: shot.from + SHOT / 2, output: file });
    console.log(file);
    files.push(file);
  }
  return files;
};
sheet(await perSetting(output, "companion", "focused"), join(output, "companions-montage.png"));
// The same scenes puzzled: both figures with their question bubbles, every label clear of them.
const work2 = mkdtempSync(join(tmpdir(), "scene-puzzled-"));
sheet(await perSetting(work2, "puzzled", "puzzled"), join(output, "puzzled-montage.png"));
rmSync(work2, { recursive: true, force: true });

const first = shown[0].from;
const last = shown.at(-1).from + shown.at(-1).frames - 1;
const started = Date.now();
await renderMedia({ composition, serveUrl, codec: "h264", inputProps: props, frameRange: [first, last], outputLocation: join(output, "strip.mp4") });
const seconds = (Date.now() - started) / 1000;
const rendered = last - first + 1;
console.log(join(output, "strip.mp4"));
console.log(`OK: ${rendered} scene frames in ${seconds.toFixed(1)} s, ${(seconds / rendered).toFixed(3)} s a frame`);
