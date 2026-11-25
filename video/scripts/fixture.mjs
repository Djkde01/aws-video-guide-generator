// The recorded props fixture, bundled with generated media, for the scripts that render it.
// The fixture's real timing is kept; its audio and images are generated here, so no media is committed.
import { execFileSync } from "node:child_process";
import { cpSync, mkdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { selectComposition } from "@remotion/renderer";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
export const props = JSON.parse(readFileSync(join(root, "fixtures/anecdote.props.json"), "utf8"));

export const ffmpeg = (...args) => execFileSync("ffmpeg", ["-nostdin", "-v", "error", "-y", ...args]);
export const probe = (file) =>
  JSON.parse(
    execFileSync("ffprobe", ["-v", "error", "-count_frames", "-show_streams", "-of", "json", file], {
      encoding: "utf8",
    }),
  ).streams;

/** Writes the fixture's media under <work>/public, bundles the site and selects the composition. */
export const prepareFixture = async (work) => {
  const publicDir = join(work, "public");
  cpSync(join(root, "public"), publicDir, { recursive: true });
  for (const slot of props.audio) {
    const file = join(publicDir, slot.src);
    mkdirSync(dirname(file), { recursive: true });
    ffmpeg("-f", "lavfi", "-i", `sine=frequency=440:duration=${slot.frames / props.fps}`, file);
  }
  for (const shot of props.shots.filter((shot) => shot.kind === "image")) {
    const file = join(publicDir, shot.image);
    mkdirSync(dirname(file), { recursive: true });
    ffmpeg("-f", "lavfi", "-i", "color=c=0xd9a066:s=1920x1080", "-frames:v", "1", file);
  }
  const serveUrl = await bundle({ entryPoint: join(root, "src/index.ts"), publicDir });
  const composition = await selectComposition({ serveUrl, id: "Video", inputProps: props });
  return { publicDir, serveUrl, composition };
};
