// The Render step: draws the render props the pipeline planned (videos/<id>/render-props.json)
// with Remotion, stores videos/<id>/video.mp4 and records what the invocation cost.
// It runs in the container built by video/Dockerfile, which holds the bundle and Chrome Headless Shell.
import { cp, mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { makeCancelSignal, openBrowser, renderMedia, selectComposition } from "@remotion/renderer";
import { costKey, guardSpend, lambdaUsd, recordedUsd } from "./cost.mjs";

// Built into the image by lambda/build.mjs. /var/task is read-only, so each render copies it.
const SITE = fileURLToPath(new URL("../site", import.meta.url));

/** Every S3 object the props play or show, once each. A URL plays as it is (src/props.ts). */
export const mediaKeys = (props) => [
  ...new Set(
    [...props.audio.map((slot) => slot.src), ...props.shots.filter((s) => s.kind === "image").map((s) => s.image)]
      .filter((src) => !/^https?:\/\//.test(src)),
  ),
];

// The render is cancelled this long before the Lambda timeout, so the handler can still record its cost.
const DEADLINE_MARGIN_MS = 30_000;

// The first invocation of a container also pays for starting it, which Lambda bills too.
let firstInvocation = true;

/** The bucket calls the handler makes. The SDK ships with the Lambda Node base image, found through NODE_PATH. */
const s3Storage = (Bucket) => {
  const { S3Client, GetObjectCommand, PutObjectCommand, paginateListObjectsV2 } =
    createRequire(import.meta.url)("@aws-sdk/client-s3");
  const client = new S3Client({});
  const body = async (Key) => (await client.send(new GetObjectCommand({ Bucket, Key }))).Body;
  return {
    listKeys: async (Prefix) => {
      const keys = [];
      for await (const page of paginateListObjectsV2({ client }, { Bucket, Prefix })) {
        keys.push(...(page.Contents ?? []).map((item) => item.Key));
      }
      return keys;
    },
    getText: async (key) => (await body(key)).transformToString(),
    getBytes: async (key) => (await body(key)).transformToByteArray(),
    put: (Key, Body, ContentType) => client.send(new PutObjectCommand({ Bucket, Key, Body, ContentType })),
  };
};

/** Logs instead of throwing, so cleanup or a cost write never replaces the render's own outcome. */
const bestEffort = async (what, action) => {
  try {
    await action();
  } catch (error) {
    console.error(`Could not ${what}:`, error);
  }
};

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
  deadlineMarginMs = DEADLINE_MARGIN_MS,
  site = SITE,
  // Chrome tabs rendering frames at once; null lets Remotion use half the vCPUs.
  concurrency = null,
}) => async (event, context) => {
  const started = firstInvocation ? performance.timeOrigin : Date.now();
  firstInvocation = false;
  const memoryMb = Number(context.memoryLimitInMB);
  const videoId = event.video.video_id;
  const work = await mkdtemp(join(tmpdir(), "render-"));
  const { cancelSignal, cancel } = makeCancelSignal();
  const deadline = setTimeout(cancel, Math.max(0, context.getRemainingTimeInMillis() - deadlineMarginMs));
  let browser;
  try {
    // The worst case is running until the timeout, on top of what this invocation already spent starting.
    const worstMs = Date.now() - started + context.getRemainingTimeInMillis();
    guardSpend(recordedUsd(await storage.listKeys("costs/")), lambdaUsd(worstMs, memoryMb), spendLimitUsd);

    const props = JSON.parse(await storage.getText(event.render_props_key));
    const serveUrl = join(work, "site");
    await cp(site, serveUrl, { recursive: true });
    // staticFile(key) serves public/<key> from the bundle.
    for (const key of mediaKeys(props)) {
      const file = join(serveUrl, "public", key);
      await mkdir(dirname(file), { recursive: true });
      await writeFile(file, await storage.getBytes(key));
    }

    // One browser for both, so a render opens Chrome once.
    browser = await launchChrome(open);
    const composition = await select({ serveUrl, id: "Video", inputProps: props, puppeteerInstance: browser });
    const output = join(work, "video.mp4");
    await render({
      composition,
      serveUrl,
      codec: "h264",
      outputLocation: output,
      inputProps: props,
      cancelSignal,
      concurrency,
      puppeteerInstance: browser,
    });
    const videoKey = `videos/${videoId}/video.mp4`;
    await storage.put(videoKey, await readFile(output), "video/mp4");
    return { ...event, video_key: videoKey, duration_seconds: props.durationInFrames / props.fps };
  } finally {
    clearTimeout(deadline);
    if (browser) await bestEffort("close Chrome", () => browser.close({ silent: true }));
    await bestEffort("remove the work directory", () => rm(work, { recursive: true, force: true }));
    // Recorded even when the render fails, so a retry adds to the total instead of hiding it.
    const usd = lambdaUsd(Date.now() - started, memoryMb);
    await bestEffort("record the render cost", () => storage.put(costKey(videoId, "render", usd), ""));
  }
};

let deployed;
export const handler = (event, context) => {
  deployed ??= makeHandler({
    storage: s3Storage(process.env.BUCKET),
    spendLimitUsd: Number(process.env.SPEND_LIMIT_USD),
    concurrency: Number(process.env.RENDER_CONCURRENCY) || null,
  });
  return deployed(event, context);
};
