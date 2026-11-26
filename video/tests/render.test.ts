import { mkdirSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { recordedUsd, SpendLimitExceeded } from "../lambda/cost.mjs";
import { chunkImageKeys, FADE_FRAMES as LAMBDA_FADE_FRAMES, makeHandler } from "../lambda/render.mjs";
import { FADE_FRAMES } from "../src/theme";

const PROPS = {
  fps: 30,
  durationInFrames: 90,
  audio: [{ src: "videos/v/audio/a.mp3", from: 0, frames: 90 }],
  shots: [
    { kind: "image", from: 0, frames: 30, image: "videos/v/a.png", zoom: false },
    { kind: "card", from: 30, frames: 30 },
    { kind: "image", from: 60, frames: 30, image: "videos/v/c.png", zoom: false },
  ],
};
// A stand-in for the bundled site the image holds; the handler copies it and adds the media under public/.
const SITE = mkdtempSync(join(tmpdir(), "render-site-"));
mkdirSync(join(SITE, "public"));
const EVENT = { video_id: "v", render_props_key: "videos/v/render-props.json", chunk: { index: 2, from: 60, to: 89 } };

/** An in-memory bucket with the calls the handler makes, and a switch to fail cost writes. */
const fakeStorage = ({ costs = [] as string[], failCostWrite = false } = {}) => {
  const objects = new Map<string, unknown>([
    ["videos/v/render-props.json", JSON.stringify(PROPS)],
    ["videos/v/audio/a.mp3", "mp3"],
    ["videos/v/a.png", "png"],
    ["videos/v/c.png", "png"],
    ...costs.map((key) => [key, ""] as [string, unknown]),
  ]);
  const reads: string[] = [];
  const types = new Map<string, string | undefined>();
  return {
    objects,
    reads,
    types,
    listKeys: async (prefix: string) => [...objects.keys()].filter((key) => key.startsWith(prefix)),
    getText: async (key: string) => (reads.push(key), String(objects.get(key))),
    getBytes: async (key: string) => (reads.push(key), new TextEncoder().encode(String(objects.get(key)))),
    put: async (key: string, body: unknown, type?: string) => {
      if (failCostWrite && key.startsWith("costs/")) throw new Error("S3 is unavailable");
      objects.set(key, body);
      types.set(key, type);
    },
  };
};

const context = (remainingMs = 900_000) => ({ memoryLimitInMB: "10240", getRemainingTimeInMillis: () => remainingMs });
const costKeys = (storage: ReturnType<typeof fakeStorage>) =>
  [...storage.objects.keys()].filter((key) => key.startsWith("costs/v/render/"));
const fakeBrowser = () => ({ closed: false, close: async function () { this.closed = true; } });
type RenderOptions = Record<string, unknown> & { outputLocation?: string | null };
const renders = (outcome: "ok" | Error, seen: RenderOptions[] = []) => ({
  openBrowser: async () => fakeBrowser(),
  selectComposition: async () => ({ id: "Video" }),
  renderMedia: async (options: RenderOptions) => {
    seen.push(options);
    if (outcome !== "ok") throw outcome;
    const { writeFile } = await import("node:fs/promises");
    await writeFile(String(options.outputLocation), "ts");
  },
});

describe("AC-render-frame-range", () => {
  it("renders only the chunk's frames without audio, stores the chunk and returns only its key", async () => {
    const storage = fakeStorage();
    const seen: RenderOptions[] = [];
    const handler = makeHandler({ storage, site: SITE, spendLimitUsd: 50, ...renders("ok", seen) });

    const state = await handler(EVENT, context());

    expect(state).toEqual({ ...EVENT, chunk_key: "videos/v/chunks/2.ts" });
    expect(seen).toHaveLength(1);
    expect(seen[0]).toMatchObject({ frameRange: [60, 89], muted: true, codec: "h264-ts", compositionStart: 0 });
    // Muted or not, Remotion fetches every <Audio> source it mounts, so the chunk draws the props without audio.
    expect(seen[0].inputProps).toEqual({ ...PROPS, audio: [] });
    expect(String(storage.objects.get("videos/v/chunks/2.ts"))).toBe("ts");
    expect(storage.types.get("videos/v/chunks/2.ts")).toBe("video/mp2t");
    // Only the image this chunk shows: no audio, and not the first shot, whose fade ends at frame 42.
    expect(storage.reads).toEqual(["videos/v/render-props.json", "videos/v/c.png"]);
    expect(costKeys(storage)).toHaveLength(1);
  });

  it("records the cost of a failed chunk and rethrows the render's own error", async () => {
    const storage = fakeStorage();
    const handler = makeHandler({ storage, site: SITE, spendLimitUsd: 50, ...renders(new Error("Chrome crashed")) });

    await expect(handler(EVENT, context())).rejects.toThrow("Chrome crashed");
    expect(costKeys(storage)).toHaveLength(1);
    expect(storage.objects.has("videos/v/chunks/2.ts")).toBe(false);
  });
});

describe("chunk images", () => {
  it("downloads each image the chunk shows once, including a shot still fading out under the next", () => {
    const props = {
      shots: [
        ...PROPS.shots,
        { kind: "image", from: 90, frames: 30, image: "videos/v/c.png", zoom: false },
        { kind: "image", from: 120, frames: 30, image: "https://example.com/x.png", zoom: false },
      ],
    };
    expect(chunkImageKeys(props, { from: 30, to: 59 })).toEqual(["videos/v/a.png"]);
    expect(chunkImageKeys(props, { from: 60, to: 119 })).toEqual(["videos/v/c.png"]);
    expect(chunkImageKeys(props, { from: 120, to: 149 })).toEqual(["videos/v/c.png"]);
  });

  it("uses the composition's fade length", () => {
    expect(LAMBDA_FADE_FRAMES).toBe(FADE_FRAMES);
  });
});

describe("Render handler", () => {
  it("renders with the Chrome tabs it is given", async () => {
    const storage = fakeStorage();
    const seen: RenderOptions[] = [];
    const handler = makeHandler({ storage, site: SITE, spendLimitUsd: 50, concurrency: 2, ...renders("ok", seen) });

    await handler(EVENT, context());
    expect(seen[0].concurrency).toBe(2);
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
      renderMedia: async (options: RenderOptions) => {
        used.push(options.puppeteerInstance);
        await renders("ok").renderMedia(options);
      },
    });

    await expect(handler(EVENT, context())).resolves.toMatchObject({ chunk_key: "videos/v/chunks/2.ts" });
    expect(launches).toBe(2);
    expect(used).toEqual([browser, browser]);
    expect(browser.closed).toBe(true);
  });

  it("keeps a refused render's SpendLimitExceeded when the cost write fails, before any download", async () => {
    const storage = fakeStorage({ costs: ["costs/other/script/x/49.99"], failCostWrite: true });
    const handler = makeHandler({ storage, site: SITE, spendLimitUsd: 50, ...renders("ok") });

    await expect(handler(EVENT, context())).rejects.toThrow(SpendLimitExceeded);
    expect(storage.reads).toEqual([]);
  });

  it("returns a finished chunk even when its cost write fails", async () => {
    const storage = fakeStorage({ failCostWrite: true });
    const handler = makeHandler({ storage, site: SITE, spendLimitUsd: 50, ...renders("ok") });

    await expect(handler(EVENT, context())).resolves.toMatchObject({ chunk_key: "videos/v/chunks/2.ts" });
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

    // Named so the workflow stops it: a retry reaches the same deadline, and pays again.
    await expect(handler(EVENT, context(1_050))).rejects.toMatchObject({ name: "DeadlineReached" });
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
