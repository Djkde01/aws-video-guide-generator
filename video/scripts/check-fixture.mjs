// Renders the recorded props fixture with Remotion and checks the MP4 with ffprobe:
// one frame per frame of narration, and an audio track as long as the video.
// The fixture's real timing is kept; its audio and images are generated here, so no media is committed.
// Usage: pnpm --filter video run check:fixture
import { execFileSync } from "node:child_process";
import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, selectComposition } from "@remotion/renderer";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const props = JSON.parse(readFileSync(join(root, "fixtures/anecdote.props.json"), "utf8"));
const work = mkdtempSync(join(tmpdir(), "video-fixture-"));

const ffmpeg = (...args) => execFileSync("ffmpeg", ["-nostdin", "-v", "error", "-y", ...args]);
const probe = (file) =>
  JSON.parse(
    execFileSync("ffprobe", ["-v", "error", "-count_frames", "-show_streams", "-of", "json", file], {
      encoding: "utf8",
    }),
  ).streams;

try {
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
  const output = join(work, "fixture.mp4");
  const started = Date.now();
  await renderMedia({ composition, serveUrl, codec: "h264", outputLocation: output, inputProps: props });
  const seconds = (Date.now() - started) / 1000;

  const streams = probe(output);
  const video = streams.find((stream) => stream.codec_type === "video");
  const audio = streams.find((stream) => stream.codec_type === "audio");
  const problems = [];
  if (Number(video?.nb_read_frames) !== props.durationInFrames) {
    problems.push(`video has ${video?.nb_read_frames} frames, the narration ${props.durationInFrames}`);
  }
  const expected = props.durationInFrames / props.fps;
  if (!audio || Math.abs(Number(audio.duration) - expected) > 0.1) {
    problems.push(`audio lasts ${audio?.duration} s, the narration ${expected.toFixed(3)} s`);
  }
  if (problems.length) {
    console.error(`FAIL: ${problems.join("; ")}`);
    process.exitCode = 1;
  } else {
    console.log(`OK: ${props.durationInFrames} frames with audio, rendered in ${seconds.toFixed(1)} s`);
  }
} finally {
  rmSync(work, { recursive: true, force: true });
}
