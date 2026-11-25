// Renders the recorded props fixture in video-only chunks by frame range, joins them with Remotion's
// combineChunks, adds the narration audio built from the props' audio slots, and checks the MP4 with ffprobe:
// one video stream with one frame per frame of narration, and one audio stream as long as the video.
// Both joins run Remotion's bundled ffmpeg, the one the Lambda image ships, not the system's.
// Usage: pnpm --filter video run check:chunks
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { combineChunks, renderMedia, RenderInternals } from "@remotion/renderer";
import { prepareFixture, probe, props } from "./fixture.mjs";

const CHUNKS = 3;
const SAMPLE_RATE = 48000;

/** Inclusive [first, last] frame ranges of equal length, the last one shorter (combineChunks needs it so). */
const chunkRanges = (durationInFrames, count) => {
  const size = Math.ceil(durationInFrames / count);
  const ranges = [];
  for (let first = 0; first < durationInFrames; first += size) {
    ranges.push([first, Math.min(first + size, durationInFrames) - 1]);
  }
  return ranges;
};

/**
 * ffmpeg arguments that add the narration to a silent video: each slot starts on its frame and is cut
 * at its last one, as the composition's <Sequence> does, and the track is padded to the video's length.
 */
const narrationArgs = ({ video, slots, files, fps, durationInFrames, output }) => {
  const seconds = durationInFrames / fps;
  const placed = slots.map(
    (slot, i) =>
      `[${i + 1}:a]aresample=${SAMPLE_RATE},atrim=end=${slot.frames / fps},` +
      `adelay=${Math.round((slot.from / fps) * SAMPLE_RATE)}S:all=1[a${i}]`,
  );
  const mix =
    `${slots.map((_, i) => `[a${i}]`).join("")}amix=inputs=${slots.length}:normalize=0:dropout_transition=0,` +
    `apad=whole_dur=${seconds},atrim=end=${seconds}[narration]`;
  return [
    "-hide_banner", "-v", "error", "-y",
    "-i", video,
    ...files.flatMap((file) => ["-i", file]),
    "-filter_complex", [...placed, mix].join(";"),
    "-map", "0:v", "-map", "[narration]",
    "-c:v", "copy", "-c:a", "aac", "-b:a", "320k", "-ar", String(SAMPLE_RATE),
    "-movflags", "faststart",
    output,
  ];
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

  // Distributed rendering, as remotion.dev/docs/distributed-rendering asks: h264-ts per chunk, the same
  // options for every chunk, compositionStart 0 for a whole composition. Muted: the audio is added once, after.
  const chunkSeconds = [];
  for (const [n, frameRange] of ranges.entries()) {
    chunkSeconds.push(
      await timed(() =>
        renderMedia({
          composition,
          serveUrl,
          codec: "h264-ts",
          frameRange,
          muted: true,
          compositionStart: 0,
          numberOfGifLoops: null,
          outputLocation: videoFiles[n],
          inputProps: props,
        }),
      ),
    );
  }

  const silent = join(work, "silent.mp4");
  const joinSeconds = await timed(() =>
    combineChunks({
      outputLocation: silent,
      videoFiles,
      audioFiles: [],
      codec: "h264",
      fps: composition.fps,
      framesPerChunk: ranges[0][1] - ranges[0][0] + 1,
      preferLossless: false,
      compositionDurationInFrames: composition.durationInFrames,
      logLevel: "error",
    }),
  );

  const output = join(work, "chunks.mp4");
  const audioSeconds = await timed(() =>
    // ponytail: internal Remotion API, the only handle on its bundled ffmpeg; pass binariesDirectory if it moves.
    RenderInternals.callFf({
      bin: "ffmpeg",
      args: narrationArgs({
        video: silent,
        slots: props.audio,
        files: props.audio.map((slot) => join(publicDir, slot.src)),
        fps: props.fps,
        durationInFrames: props.durationInFrames,
        output,
      }),
      indent: false,
      logLevel: "error",
      binariesDirectory: null,
      cancelSignal: undefined,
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
