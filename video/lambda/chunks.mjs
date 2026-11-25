// Rendering in chunks: the options every chunk renders with, the join, and the narration added once after it.
// Shared by the Render and Concat handlers and by scripts/check-chunks.mjs, which proves them on the fixture.
// Both the join and the mix run the ffmpeg Remotion bundles (@remotion/compositor-*), so the image needs no other.
import { combineChunks, RenderInternals } from "@remotion/renderer";

// The same for every chunk, so combineChunks joins them without re-encoding
// (remotion.dev/docs/distributed-rendering). A chunk is MPEG-TS, stored as .ts.
export const CHUNK_OPTIONS = { codec: "h264-ts", muted: true, compositionStart: 0, numberOfGifLoops: null };

const SAMPLE_RATE = 48000;

/** Joins the video-only chunks, in the order given, into a silent h264 MP4 without re-encoding. */
export const joinChunks = ({ videoFiles, outputLocation, fps, framesPerChunk, durationInFrames, cancelSignal }) =>
  combineChunks({
    outputLocation,
    videoFiles,
    audioFiles: [],
    codec: "h264",
    fps,
    // Every chunk but the last has this length; with no audio chunks it only sizes the progress.
    framesPerChunk,
    preferLossless: false,
    compositionDurationInFrames: durationInFrames,
    cancelSignal,
    logLevel: "error",
  });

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

/** Mixes the narration slots (local files or URLs, in slot order) into the silent video as one AAC track. */
export const addNarration = ({ cancelSignal, ...options }) =>
  // RenderInternals.callFf is internal to Remotion 4.0.529, pinned in package.json, and the only handle on its
  // bundled ffmpeg. A version change must rerun `pnpm --filter video run check:chunks`.
  RenderInternals.callFf({
    bin: "ffmpeg",
    args: narrationArgs(options),
    indent: false,
    logLevel: "error",
    binariesDirectory: null,
    cancelSignal,
  });
