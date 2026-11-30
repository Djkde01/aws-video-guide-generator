import { readFileSync, writeFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { ChunkMissing, makeHandler } from "../lambda/concat.mjs";
import { SpendLimitExceeded } from "../lambda/cost.mjs";

const PROPS = {
  fps: 30,
  durationInFrames: 75,
  audio: [
    { src: "videos/v/audio/a.mp3", from: 0, frames: 40 },
    { src: "videos/v/audio/b.mp3", from: 40, frames: 35 },
  ],
  shots: [],
};
// Out of index order, as a Map's results or an S3 listing may come.
const EVENT = {
  video_id: "v",
  render_props_key: "videos/v/render-props.json",
  chunks: [
    { index: 1, from: 30, to: 59 },
    { index: 2, from: 60, to: 74 },
    { index: 0, from: 0, to: 29 },
  ],
};

/** An in-memory bucket that lists keys in reverse, records writes in order, and can fail cost writes. */
const fakeStorage = ({ costs = [] as string[], chunks = [0, 1, 2], failCostWrite = false } = {}) => {
  const objects = new Map<string, unknown>([
    ["videos/v/render-props.json", JSON.stringify(PROPS)],
    ["videos/v/audio/a.mp3", "a"],
    ["videos/v/audio/b.mp3", "b"],
    ...chunks.map((n) => [`videos/v/chunks/${n}.ts`, `chunk ${n}`] as [string, unknown]),
    ...costs.map((key) => [key, ""] as [string, unknown]),
  ]);
  const reads: string[] = [];
  const writes: { key: string; body: unknown; type?: string }[] = [];
  return {
    objects,
    reads,
    writes,
    listKeys: async (prefix: string) => [...objects.keys()].filter((key) => key.startsWith(prefix)).reverse(),
    getText: async (key: string) => (reads.push(key), String(objects.get(key))),
    getBytes: async (key: string) => (reads.push(key), new TextEncoder().encode(String(objects.get(key)))),
    put: async (key: string, body: unknown, type?: string) => {
      if (failCostWrite && key.startsWith("costs/")) throw new Error("S3 is unavailable");
      objects.set(key, body);
      writes.push({ key, body, type });
    },
  };
};

const context = (remainingMs = 300_000) => ({ memoryLimitInMB: "1024", getRemainingTimeInMillis: () => remainingMs });
const costKeys = (storage: ReturnType<typeof fakeStorage>) =>
  [...storage.objects.keys()].filter((key) => key.startsWith("costs/v/concat/"));

type JoinOptions = { videoFiles: string[]; outputLocation: string; framesPerChunk: number; durationInFrames: number };
type NarrationOptions = { video: string; files: string[]; output: string; slots: unknown[] };
/** Stand-ins for the join and the audio mix that record what they were given and write real files. */
const media = (joinOutcome: "ok" | Error = "ok") => {
  const joined: string[][] = [];
  const joins: JoinOptions[] = [];
  const narrations: NarrationOptions[] = [];
  return {
    joined,
    joins,
    narrations,
    joinChunks: async (options: JoinOptions) => {
      joins.push(options);
      if (joinOutcome !== "ok") throw joinOutcome;
      joined.push(options.videoFiles.map((file) => readFileSync(file, "utf8")));
      writeFileSync(options.outputLocation, "silent");
    },
    addNarration: async (options: NarrationOptions) => {
      narrations.push({ ...options, files: options.files.map((file) => readFileSync(file, "utf8")) });
      writeFileSync(options.output, "mp4");
    },
  };
};

describe("AC-concat-video", () => {
  it("joins the chunks in index order, adds the narration and stores the video", async () => {
    const storage = fakeStorage();
    const fakes = media();
    const handler = makeHandler({ storage, spendLimitUsd: 50, ...fakes });

    const state = await handler(EVENT, context());

    expect(state).toEqual({ ...EVENT, video_key: "videos/v/video.mp4" });
    expect(fakes.joined).toEqual([["chunk 0", "chunk 1", "chunk 2"]]);
    expect(fakes.joins[0]).toMatchObject({ framesPerChunk: 30, durationInFrames: 75 });
    expect(fakes.narrations[0]).toMatchObject({ files: ["a", "b"], slots: PROPS.audio });
    expect(String(storage.objects.get("videos/v/video.mp4"))).toBe("mp4");
    expect(costKeys(storage)).toHaveLength(1);
  });

  it("writes the concat fragment last, after the video, in the stage contract's shape", async () => {
    const storage = fakeStorage();
    const handler = makeHandler({ storage, spendLimitUsd: 50, ...media() });

    await handler(EVENT, context());

    const keys = storage.writes.map((write) => write.key).filter((key) => !key.startsWith("costs/"));
    expect(keys).toEqual(["videos/v/video.mp4", "videos/v/meta/concat.json"]);
    expect(storage.writes[0].type).toBe("video/mp4");
    const fragment = JSON.parse(String(storage.objects.get("videos/v/meta/concat.json")));
    expect(fragment).toEqual({
      stage: "concat",
      status: "done",
      written_at: expect.stringMatching(/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}\+00:00$/),
      data: { video_key: "videos/v/video.mp4", duration_seconds: 2.5 },
    });
  });

  it("refuses a missing chunk with ChunkMissing before any join, and records its cost", async () => {
    const storage = fakeStorage({ chunks: [0, 2] });
    const fakes = media();
    const handler = makeHandler({ storage, spendLimitUsd: 50, ...fakes });

    const refused = handler(EVENT, context());

    await expect(refused).rejects.toThrow(ChunkMissing);
    await expect(refused).rejects.toMatchObject({ name: "ChunkMissing", message: expect.stringContaining("videos/v/chunks/1.ts") });
    expect(fakes.joins).toEqual([]);
    expect(storage.reads.filter((key) => key.includes("/chunks/"))).toEqual([]);
    expect(storage.objects.has("videos/v/meta/concat.json")).toBe(false);
    expect(costKeys(storage)).toHaveLength(1);
  });

  it("records the cost when the join throws, writes no fragment and rethrows the join's own error", async () => {
    const storage = fakeStorage();
    const handler = makeHandler({ storage, spendLimitUsd: 50, ...media(new Error("ffmpeg exited with code 1")) });

    await expect(handler(EVENT, context())).rejects.toThrow("ffmpeg exited with code 1");
    expect(costKeys(storage)).toHaveLength(1);
    expect(storage.objects.has("videos/v/video.mp4")).toBe(false);
    expect(storage.objects.has("videos/v/meta/concat.json")).toBe(false);
  });
});

describe("Concat handler", () => {
  it("keeps a refused concat's SpendLimitExceeded when the cost write fails, before any download", async () => {
    const storage = fakeStorage({ costs: ["costs/other/script/x/49.999"], failCostWrite: true });
    const handler = makeHandler({ storage, spendLimitUsd: 50, ...media() });

    await expect(handler(EVENT, context())).rejects.toThrow(SpendLimitExceeded);
    expect(storage.reads).toEqual([]);
  });

  it("returns a finished video even when its cost write fails", async () => {
    const storage = fakeStorage({ failCostWrite: true });
    const handler = makeHandler({ storage, spendLimitUsd: 50, ...media() });

    await expect(handler(EVENT, context())).resolves.toMatchObject({ video_key: "videos/v/video.mp4" });
  });

  it("cancels a join that would reach the timeout, leaving time to record its cost", async () => {
    const storage = fakeStorage();
    let cancelled = false;
    const handler = makeHandler({
      storage,
      spendLimitUsd: 50,
      deadlineMarginMs: 1_000,
      ...media(),
      joinChunks: ({ cancelSignal }: { cancelSignal?: (callback: () => void) => void }) =>
        new Promise<void>((_, reject) => cancelSignal?.(() => ((cancelled = true), reject(new Error("join cancelled"))))),
    });

    // Named so the workflow stops it: a retry reaches the same deadline, and pays again.
    await expect(handler(EVENT, context(1_050))).rejects.toMatchObject({ name: "DeadlineReached" });
    expect(cancelled).toBe(true);
    expect(costKeys(storage)).toHaveLength(1);
  });
});
