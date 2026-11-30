// Renders the recorded props fixture in video-only chunks by frame range, joins them with Remotion's
// combineChunks, adds the narration audio built from the props' audio slots, and checks the MP4 with ffprobe:
// one video stream with one frame per frame of narration, and one audio stream as long as the video.
// The chunk options, the join and the mix are the Lambda handlers' own (lambda/chunks.mjs), which run
// Remotion's bundled ffmpeg, the one the Lambda image ships, not the system's.
// Usage: pnpm --filter video run check:chunks
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { renderMedia } from "@remotion/renderer";
import { addNarration, CHUNK_OPTIONS, joinChunks } from "../lambda/chunks.mjs";
import { prepareFixture, probe, props } from "./fixture.mjs";

const CHUNKS = 3;

/** Inclusive [first, last] frame ranges of equal length, the last one shorter (combineChunks needs it so). */
const chunkRanges = (durationInFrames, count) => {
  const size = Math.ceil(durationInFrames / count);
  const ranges = [];
  for (let first = 0; first < durationInFrames; first += size) {
    ranges.push([first, Math.min(first + size, durationInFrames) - 1]);
  }
  return ranges;
};

const work = mkdtempSync(join(tmpdir(), "video-chunks-"));
const timed = async (action) => {
  const started = Date.now();
  await action();
  return (Date.now() - started) / 1000;
};

try {
  const { publicDir, serveUrl, composition } = await prepareFixture(work);
  const ranges = chunkRanges(composition.durationInFrames, CHUNKS);
  const videoFiles = ranges.map((_, n) => join(work, `chunk-${n}.ts`));

  // Each chunk as the Render handler draws it: the shared chunk options, and the props without audio slots.
  const chunkSeconds = [];
  for (const [n, frameRange] of ranges.entries()) {
    chunkSeconds.push(
      await timed(() =>
        renderMedia({
          ...CHUNK_OPTIONS,
          composition,
          serveUrl,
          frameRange,
          outputLocation: videoFiles[n],
          inputProps: { ...props, audio: [] },
        }),
      ),
    );
  }

  const silent = join(work, "silent.mp4");
  const joinSeconds = await timed(() =>
    joinChunks({
      videoFiles,
      outputLocation: silent,
      fps: composition.fps,
      framesPerChunk: ranges[0][1] - ranges[0][0] + 1,
      durationInFrames: composition.durationInFrames,
    }),
  );

  const output = join(work, "chunks.mp4");
  const audioSeconds = await timed(() =>
    addNarration({
      video: silent,
      slots: props.audio,
      files: props.audio.map((slot) => join(publicDir, slot.src)),
      fps: props.fps,
      durationInFrames: props.durationInFrames,
      output,
    }),
  );

  const streams = probe(output);
  const videos = streams.filter((stream) => stream.codec_type === "video");
  const audios = streams.filter((stream) => stream.codec_type === "audio");
  const problems = [];
  if (videos.length !== 1 || audios.length !== 1) {
    problems.push(`${videos.length} video and ${audios.length} audio streams, expected 1 and 1`);
  }
  if (Number(videos[0]?.nb_read_frames) !== props.durationInFrames) {
    problems.push(`video has ${videos[0]?.nb_read_frames} frames, the narration ${props.durationInFrames}`);
  }
  const expected = props.durationInFrames / props.fps;
  if (Math.abs(Number(audios[0]?.duration) - expected) > 0.1) {
    problems.push(`audio lasts ${audios[0]?.duration} s, the narration ${expected.toFixed(3)} s`);
  }
  const rendered = chunkSeconds.reduce((total, seconds) => total + seconds, 0);
  if (problems.length) {
    console.error(`FAIL: ${problems.join("; ")}`);
    process.exitCode = 1;
  } else {
    console.log(
      `OK: ${props.durationInFrames} frames in ${ranges.length} chunks with audio; ` +
        `chunks ${chunkSeconds.map((s) => s.toFixed(1)).join(" + ")} = ${rendered.toFixed(1)} s, ` +
        `join ${joinSeconds.toFixed(1)} s, audio ${audioSeconds.toFixed(1)} s`,
    );
  }
} finally {
  rmSync(work, { recursive: true, force: true });
}
