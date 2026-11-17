// The Render step: draws the render props the pipeline planned (videos/<id>/render-props.json)
// with Remotion, stores videos/<id>/video.mp4 and records what the invocation cost.
// It runs in the container built by video/Dockerfile, which holds the bundle and Chrome Headless Shell.
import { cp, mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { renderMedia, selectComposition } from "@remotion/renderer";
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

// The first invocation of a container also pays for starting it, which Lambda bills too.
let firstInvocation = true;

export const handler = async (event, context) => {
  const started = firstInvocation ? performance.timeOrigin : Date.now();
  firstInvocation = false;
  // The SDK ships with the Lambda Node base image and is found through NODE_PATH,
  // which only CommonJS resolution reads.
  const { S3Client, GetObjectCommand, PutObjectCommand, paginateListObjectsV2 } =
    createRequire(import.meta.url)("@aws-sdk/client-s3");
  const s3 = new S3Client({});
  const Bucket = process.env.BUCKET;
  const memoryMb = Number(context.memoryLimitInMB);
  const videoId = event.video.video_id;
  const work = await mkdtemp(join(tmpdir(), "render-"));
  try {
    const keys = [];
    for await (const page of paginateListObjectsV2({ client: s3 }, { Bucket, Prefix: "costs/" })) {
      keys.push(...(page.Contents ?? []).map((item) => item.Key));
    }
    // The worst case is running until the timeout.
    guardSpend(recordedUsd(keys), lambdaUsd(context.getRemainingTimeInMillis(), memoryMb), Number(process.env.SPEND_LIMIT_USD));

    const read = async (Key) => (await s3.send(new GetObjectCommand({ Bucket, Key }))).Body;
    const props = JSON.parse(await (await read(event.render_props_key)).transformToString());
    const serveUrl = join(work, "site");
    await cp(SITE, serveUrl, { recursive: true });
    // staticFile(key) serves public/<key> from the bundle.
    for (const key of mediaKeys(props)) {
      const file = join(serveUrl, "public", key);
      await mkdir(dirname(file), { recursive: true });
      await writeFile(file, await (await read(key)).transformToByteArray());
    }

    const composition = await selectComposition({ serveUrl, id: "Video", inputProps: props });
    const output = join(work, "video.mp4");
    await renderMedia({ composition, serveUrl, codec: "h264", outputLocation: output, inputProps: props });
    const videoKey = `videos/${videoId}/video.mp4`;
    await s3.send(
      new PutObjectCommand({ Bucket, Key: videoKey, Body: await readFile(output), ContentType: "video/mp4" }),
    );
    return { ...event, video_key: videoKey, duration_seconds: props.durationInFrames / props.fps };
  } finally {
    await rm(work, { recursive: true, force: true });
    // Recorded even when the render fails, so a retry adds to the total instead of hiding it.
    const usd = lambdaUsd(Date.now() - started, memoryMb);
    await s3.send(new PutObjectCommand({ Bucket, Key: costKey(videoId, "render", usd), Body: "" }));
  }
};
