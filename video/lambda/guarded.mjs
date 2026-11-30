// What the Render and Concat handlers share: the bucket calls, and the guard around a paid step that
// refuses past the spend limit, cancels before the Lambda timeout and records its cost even when it fails.
import { mkdtemp, rm } from "node:fs/promises";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { makeCancelSignal } from "@remotion/renderer";
import { costKey, guardSpend, lambdaUsd, recordedUsd } from "./cost.mjs";

// The step is cancelled this long before the Lambda timeout, so the handler can still record its cost.
export const DEADLINE_MARGIN_MS = 30_000;

export class DeadlineReached extends Error {
  // The workflow matches this name to stop without a retry: a retry reaches the same deadline, and pays again.
  name = "DeadlineReached";
}

// The first invocation of a container also pays for starting it, which Lambda bills too.
let firstInvocation = true;

/** The bucket calls the handlers make. The SDK ships with the Lambda Node base image, found through NODE_PATH. */
export const s3Storage = (Bucket) => {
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

/** Logs instead of throwing, so cleanup or a cost write never replaces the step's own outcome. */
export const bestEffort = async (what, action) => {
  try {
    await action();
  } catch (error) {
    console.error(`Could not ${what}:`, error);
  }
};

/**
 * A Lambda handler that runs `work(event, { work, cancelSignal })` for event.video_id inside the guard:
 * the spend guard first, a cancel deadlineMarginMs before the timeout that fails the step as DeadlineReached,
 * a scratch directory removed after,
 * and the invocation's cost recorded under costs/<video_id>/<step>/ whatever the outcome.
 */
export const guarded = ({ step, storage, spendLimitUsd, deadlineMarginMs = DEADLINE_MARGIN_MS }, run) =>
  async (event, context) => {
    const started = firstInvocation ? performance.timeOrigin : Date.now();
    firstInvocation = false;
    const memoryMb = Number(context.memoryLimitInMB);
    const work = await mkdtemp(join(tmpdir(), `${step}-`));
    const { cancelSignal, cancel } = makeCancelSignal();
    let deadlineReached = false;
    const stop = () => ((deadlineReached = true), cancel());
    const deadline = setTimeout(stop, Math.max(0, context.getRemainingTimeInMillis() - deadlineMarginMs));
    try {
      // The worst case is running until the timeout, on top of what this invocation already spent starting.
      const worstMs = Date.now() - started + context.getRemainingTimeInMillis();
      guardSpend(recordedUsd(await storage.listKeys("costs/")), lambdaUsd(worstMs, memoryMb), spendLimitUsd);
      return await run(event, { work, cancelSignal });
    } catch (error) {
      if (!deadlineReached) throw error;
      throw new DeadlineReached(`The ${step} step of ${event.video_id} reached its deadline`, { cause: error });
    } finally {
      clearTimeout(deadline);
      await bestEffort("remove the work directory", () => rm(work, { recursive: true, force: true }));
      // Recorded even when the step fails, so a retry adds to the total instead of hiding it.
      const usd = lambdaUsd(Date.now() - started, memoryMb);
      await bestEffort(`record the ${step} cost`, () => storage.put(costKey(event.video_id, step, usd), ""));
    }
  };
