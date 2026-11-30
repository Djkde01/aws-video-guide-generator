// The Concat step, the last of a video: joins the chunks the Render step stored (videos/<id>/chunks/<index>.ts)
// in index order, adds the narration the render props list, stores videos/<id>/video.mp4 and then writes
// videos/<id>/meta/concat.json, whose existence is what makes the API list the video.
// It runs in the Render image (video/Dockerfile) and needs no Chrome: only the ffmpeg Remotion bundles.
import { readFile, writeFile } from "node:fs/promises";
import { extname, join } from "node:path";
import { addNarration, joinChunks } from "./chunks.mjs";
import { guarded, s3Storage } from "./guarded.mjs";

export class ChunkMissing extends Error {
  // The workflow matches this name to stop without a retry: a retry finds the same chunks.
  name = "ChunkMissing";
}

const isUrl = (src) => /^https?:\/\//.test(src);

/**
 * The handler with what it reaches outside injected, so tests can stand in for S3 and the join.
 * The event names the chunks by their ranges, as the Assemble step planned them: {index, from, to}.
 * @param {{
 *   storage: { listKeys: (prefix: string) => Promise<string[]>, getText: (key: string) => Promise<string>,
 *     getBytes: (key: string) => Promise<Uint8Array>, put: (key: string, body: unknown, type?: string) => Promise<unknown> },
 *   spendLimitUsd: number,
 *   joinChunks?: (options: any) => Promise<unknown>,
 *   addNarration?: (options: any) => Promise<unknown>,
 *   deadlineMarginMs?: number,
 * }} dependencies
 */
export const makeHandler = ({
  storage,
  spendLimitUsd,
  joinChunks: join_ = joinChunks,
  addNarration: narrate = addNarration,
  deadlineMarginMs,
}) =>
  guarded({ step: "concat", storage, spendLimitUsd, deadlineMarginMs }, async (event, { work, cancelSignal }) => {
    const videoId = event.video_id;
    const chunks = [...event.chunks].sort((a, b) => a.index - b.index);
    const chunkKeys = chunks.map((chunk) => `videos/${videoId}/chunks/${chunk.index}.ts`);
    // Checked before any download or join, so a missing chunk fails fast and names itself.
    const stored = new Set(await storage.listKeys(`videos/${videoId}/chunks/`));
    const missing = chunkKeys.filter((key) => !stored.has(key));
    if (!chunks.length || missing.length) {
      throw new ChunkMissing(`Video ${videoId} cannot be joined, missing: ${missing.join(", ") || "every chunk"}`);
    }

    const props = JSON.parse(await storage.getText(event.render_props_key));
    const videoFiles = [];
    for (const [n, key] of chunkKeys.entries()) {
      videoFiles.push(join(work, `chunk-${chunks[n].index}.ts`));
      await writeFile(videoFiles[n], await storage.getBytes(key));
    }
    const audioFiles = [];
    for (const [n, slot] of props.audio.entries()) {
      if (isUrl(slot.src)) {
        audioFiles.push(slot.src);
        continue;
      }
      audioFiles.push(join(work, `audio-${n}${extname(slot.src)}`));
      await writeFile(audioFiles[n], await storage.getBytes(slot.src));
    }

    const silent = join(work, "silent.mp4");
    await join_({
      videoFiles,
      outputLocation: silent,
      fps: props.fps,
      framesPerChunk: chunks[0].to - chunks[0].from + 1,
      durationInFrames: props.durationInFrames,
      cancelSignal,
    });
    const output = join(work, "video.mp4");
    await narrate({
      video: silent,
      slots: props.audio,
      files: audioFiles,
      fps: props.fps,
      durationInFrames: props.durationInFrames,
      output,
      cancelSignal,
    });

    const videoKey = `videos/${videoId}/video.mp4`;
    await storage.put(videoKey, await readFile(output), "video/mp4");
    // Last: once it exists the API lists the video. The timestamp matches the Python stages' isoformat().
    const fragment = {
      stage: "concat",
      status: "done",
      written_at: new Date().toISOString().replace("Z", "+00:00"),
      data: { video_key: videoKey, duration_seconds: props.durationInFrames / props.fps },
    };
    await storage.put(`videos/${videoId}/meta/concat.json`, JSON.stringify(fragment), "application/json");
    return { ...event, video_key: videoKey };
  });

let deployed;
export const handler = (event, context) => {
  deployed ??= makeHandler({
    storage: s3Storage(process.env.BUCKET),
    spendLimitUsd: Number(process.env.SPEND_LIMIT_USD),
  });
  return deployed(event, context);
};
