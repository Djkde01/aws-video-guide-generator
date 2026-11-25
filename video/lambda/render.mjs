// The Render step, one chunk per invocation: draws the frames [chunk.from, chunk.to] (inclusive) of the render props
// the pipeline planned (videos/<id>/render-props.json) with Remotion, video only, stores them as
// videos/<id>/chunks/<index>.ts and records what the invocation cost. Concat joins the chunks and adds the audio.
// It runs in the container built by video/Dockerfile, which holds the bundle and Chrome Headless Shell.
import { cp, mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { openBrowser, renderMedia, selectComposition } from "@remotion/renderer";
import { CHUNK_OPTIONS } from "./chunks.mjs";
import { bestEffort, guarded, s3Storage } from "./guarded.mjs";

// Built into the image by lambda/build.mjs. /var/task is read-only, so each render copies it.
const SITE = fileURLToPath(new URL("../site", import.meta.url));

// Each shot stays this many frames past its end, under the next one's fade in. Mirrors src/theme.ts.
export const FADE_FRAMES = 12;

/** The S3 images the chunk's frames show, once each. Audio is never needed: chunks are muted. A URL plays as it is. */
export const chunkImageKeys = (props, { from, to }) => [
  ...new Set(
    props.shots
      .filter((shot) => shot.kind === "image" && shot.from <= to && shot.from + shot.frames + FADE_FRAMES > from)
      .map((shot) => shot.image)
      .filter((src) => !/^https?:\/\//.test(src)),
  ),
];

/**
 * A cold container can take longer to start Chrome than Remotion's fixed 25-second launch timeout,
 * while its image is still loading. A second launch reads the browser from the warmed cache.
 */
const launchChrome = async (open) => {
  try {
    return await open("chrome");
  } catch (error) {
    console.error("Chrome did not start, opening it again:", error);
    return open("chrome");
  }
};

/**
 * The handler with what it reaches outside injected, so tests can stand in for S3 and Remotion.
 * @param {{
 *   storage: { listKeys: (prefix: string) => Promise<string[]>, getText: (key: string) => Promise<string>,
 *     getBytes: (key: string) => Promise<Uint8Array>, put: (key: string, body: unknown, type?: string) => Promise<unknown> },
 *   spendLimitUsd: number,
 *   openBrowser?: (browser: "chrome") => Promise<any>,
 *   selectComposition?: (options: any) => Promise<any>,
 *   renderMedia?: (options: any) => Promise<unknown>,
 *   deadlineMarginMs?: number,
 *   site?: string,
 *   concurrency?: number | null,
 * }} dependencies
 */
export const makeHandler = ({
  storage,
  spendLimitUsd,
  openBrowser: open = openBrowser,
  selectComposition: select = selectComposition,
  renderMedia: render = renderMedia,
  deadlineMarginMs,
  site = SITE,
  // Chrome tabs rendering frames at once; null lets Remotion use half the vCPUs.
  concurrency = null,
}) =>
  guarded({ step: "render", storage, spendLimitUsd, deadlineMarginMs }, async (event, { work, cancelSignal }) => {
    const { index, from, to } = event.chunk;
    // Muted or not, Remotion fetches every <Audio> source it mounts; without the slots the frames are the same.
    const props = { ...JSON.parse(await storage.getText(event.render_props_key)), audio: [] };
    const serveUrl = join(work, "site");
    await cp(site, serveUrl, { recursive: true });
    // staticFile(key) serves public/<key> from the bundle.
    for (const key of chunkImageKeys(props, { from, to })) {
      const file = join(serveUrl, "public", key);
      await mkdir(dirname(file), { recursive: true });
      await writeFile(file, await storage.getBytes(key));
    }

    let browser;
    try {
      // One browser for both, so a render opens Chrome once.
      browser = await launchChrome(open);
      const composition = await select({ serveUrl, id: "Video", inputProps: props, puppeteerInstance: browser });
      const output = join(work, "chunk.ts");
      await render({
        ...CHUNK_OPTIONS,
        composition,
        serveUrl,
        frameRange: [from, to],
        outputLocation: output,
        inputProps: props,
        cancelSignal,
        concurrency,
        puppeteerInstance: browser,
      });
      const chunkKey = `videos/${event.video_id}/chunks/${index}.ts`;
      await storage.put(chunkKey, await readFile(output), "video/mp2t");
      return { ...event, chunk_key: chunkKey };
    } finally {
      if (browser) await bestEffort("close Chrome", () => browser.close({ silent: true }));
    }
  });

let deployed;
export const handler = (event, context) => {
  deployed ??= makeHandler({
    storage: s3Storage(process.env.BUCKET),
    spendLimitUsd: Number(process.env.SPEND_LIMIT_USD),
    concurrency: Number(process.env.RENDER_CONCURRENCY) || null,
  });
  return deployed(event, context);
};
