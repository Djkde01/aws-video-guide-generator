import { mkdirSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { recordedUsd, SpendLimitExceeded } from "../lambda/cost.mjs";
import { makeHandler } from "../lambda/render.mjs";

const PROPS = {
  fps: 30,
  durationInFrames: 90,
  audio: [{ src: "videos/v/audio/a.mp3", from: 0, frames: 90 }],
  shots: [{ kind: "card", from: 0, frames: 90 }],
};
// A stand-in for the bundled site the image holds; the handler copies it and adds the media under public/.
const SITE = mkdtempSync(join(tmpdir(), "render-site-"));
mkdirSync(join(SITE, "public"));
const EVENT = { video: { video_id: "v" }, render_props_key: "videos/v/render-props.json" };

/** An in-memory bucket with the calls the handler makes, and a switch to fail cost writes. */
const fakeStorage = ({ costs = [] as string[], failCostWrite = false } = {}) => {
  const objects = new Map<string, unknown>([
    ["videos/v/render-props.json", JSON.stringify(PROPS)],
    ["videos/v/audio/a.mp3", "mp3"],
    ...costs.map((key) => [key, ""] as [string, unknown]),
  ]);
  const reads: string[] = [];
  return {
    objects,
    reads,
    listKeys: async (prefix: string) => [...objects.keys()].filter((key) => key.startsWith(prefix)),
    getText: async (key: string) => (reads.push(key), String(objects.get(key))),
    getBytes: async (key: string) => (reads.push(key), new TextEncoder().encode(String(objects.get(key)))),
    put: async (key: string, body: unknown) => {
      if (failCostWrite && key.startsWith("costs/")) throw new Error("S3 is unavailable");
      objects.set(key, body);
    },
  };
};

const context = (remainingMs = 900_000) => ({ memoryLimitInMB: "10240", getRemainingTimeInMillis: () => remainingMs });
const costKeys = (storage: ReturnType<typeof fakeStorage>) =>
  [...storage.objects.keys()].filter((key) => key.startsWith("costs/v/render/"));
const fakeBrowser = () => ({ closed: false, close: async function () { this.closed = true; } });
const renders = (outcome: "ok" | Error) => ({
  openBrowser: async () => fakeBrowser(),
  selectComposition: async () => ({ id: "Video" }),
  renderMedia: async ({ outputLocation }: { outputLocation?: string | null }) => {
    if (outcome !== "ok") throw outcome;
    const { writeFile } = await import("node:fs/promises");
    await writeFile(String(outputLocation), "mp4");
  },
});

describe("Render handler", () => {
  it("stores the video, records one render cost and returns the video key and duration", async () => {
    const storage = fakeStorage();
    const handler = makeHandler({ storage, site: SITE, spendLimitUsd: 50, ...renders("ok") });

    const state = await handler(EVENT, context());

    expect(state).toEqual({ ...EVENT, video_key: "videos/v/video.mp4", duration_seconds: 3 });
    expect(String(storage.objects.get("videos/v/video.mp4"))).toBe("mp4");
    expect(costKeys(storage)).toHaveLength(1);
    expect(storage.reads).toContain("videos/v/audio/a.mp3");
  });

  it("renders with the Chrome tabs it is given", async () => {
    const storage = fakeStorage();
    let concurrency: unknown;
    const handler = makeHandler({
      storage,
      site: SITE,
      spendLimitUsd: 50,
      concurrency: 2,
      openBrowser: async () => fakeBrowser(),
      selectComposition: async () => ({ id: "Video" }),
      renderMedia: async (options: { concurrency?: number; outputLocation?: string | null }) => {
        concurrency = options.concurrency;
        await renders("ok").renderMedia(options);
      },
    });

    await handler(EVENT, context());
    expect(concurrency).toBe(2);
  });

  it("opens Chrome again when a cold container misses its launch timeout, and renders in that one browser", async () => {
    const storage = fakeStorage();
    const browser = fakeBrowser();
    const used: unknown[] = [];
    let launches = 0;
    const handler = makeHandler({
      storage,
      site: SITE,
      spendLimitUsd: 50,
      openBrowser: async () => {
        launches += 1;
        if (launches === 1) throw new Error("Timed out after 25000 ms while trying to connect to the browser!");
        return browser;
      },
      selectComposition: async ({ puppeteerInstance }: { puppeteerInstance?: unknown }) => {
        used.push(puppeteerInstance);
        return { id: "Video" };
      },
      renderMedia: async (options: { puppeteerInstance?: unknown; outputLocation?: string | null }) => {
        used.push(options.puppeteerInstance);
        await renders("ok").renderMedia(options);
      },
    });

    await expect(handler(EVENT, context())).resolves.toMatchObject({ video_key: "videos/v/video.mp4" });
    expect(launches).toBe(2);
    expect(used).toEqual([browser, browser]);
    expect(browser.closed).toBe(true);
  });

  it("records the cost of a failed render and rethrows the render's own error", async () => {
    const storage = fakeStorage();
    const handler = makeHandler({ storage, site: SITE, spendLimitUsd: 50, ...renders(new Error("Chrome crashed")) });

    await expect(handler(EVENT, context())).rejects.toThrow("Chrome crashed");
    expect(costKeys(storage)).toHaveLength(1);
  });

  it("keeps a refused render's SpendLimitExceeded when the cost write fails, before any download", async () => {
    const storage = fakeStorage({ costs: ["costs/other/script/x/49.99"], failCostWrite: true });
    const handler = makeHandler({ storage, site: SITE, spendLimitUsd: 50, ...renders("ok") });

    await expect(handler(EVENT, context())).rejects.toThrow(SpendLimitExceeded);
    expect(storage.reads).toEqual([]);
  });

  it("returns a finished render even when its cost write fails", async () => {
    const storage = fakeStorage({ failCostWrite: true });
    const handler = makeHandler({ storage, site: SITE, spendLimitUsd: 50, ...renders("ok") });

    await expect(handler(EVENT, context())).resolves.toMatchObject({ video_key: "videos/v/video.mp4" });
  });

  it("cancels a render that would reach the timeout, leaving time to record its cost", async () => {
    const storage = fakeStorage();
    let cancelled = false;
    const handler = makeHandler({
      storage,
      site: SITE,
      spendLimitUsd: 50,
      deadlineMarginMs: 1_000,
      openBrowser: async () => fakeBrowser(),
      selectComposition: async () => ({ id: "Video" }),
      renderMedia: ({ cancelSignal }: { cancelSignal?: (callback: () => void) => void }) =>
        new Promise<void>((_, reject) => cancelSignal?.(() => ((cancelled = true), reject(new Error("renderMedia() got cancelled"))))),
    });

    await expect(handler(EVENT, context(1_050))).rejects.toThrow("cancelled");
    expect(cancelled).toBe(true);
    expect(costKeys(storage)).toHaveLength(1);
  });
});

describe("recorded spend", () => {
  it("refuses a cost key without a finite amount, so the spend guard cannot fail open", () => {
    expect(() => recordedUsd(["costs/a/script/x/0.25", "costs/b/plan/y/not-a-number"])).toThrow(
      "costs/b/plan/y/not-a-number",
    );
  });
});
