// Renders the recorded props fixture with Remotion and checks the MP4 with ffprobe:
// one frame per frame of narration, and an audio track as long as the video.
// Usage: pnpm --filter video run check:fixture
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { renderMedia } from "@remotion/renderer";
import { prepareFixture, probe, props } from "./fixture.mjs";

const work = mkdtempSync(join(tmpdir(), "video-fixture-"));

try {
  const { serveUrl, composition } = await prepareFixture(work);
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
