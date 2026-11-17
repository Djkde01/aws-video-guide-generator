import { describe, expect, it } from "vitest";
import { costKey, guardSpend, lambdaUsd, recordedUsd, SpendLimitExceeded } from "../lambda/cost.mjs";
import { mediaKeys } from "../lambda/render.mjs";

describe("AC-render-spend-recorded", () => {
  it("prices a render from its billed duration and memory, request included", () => {
    // 10 GB for 300 s at the x86 price in us-west-2, plus one request.
    expect(lambdaUsd(300_000, 10_240)).toBeCloseTo(3000 * 0.0000166667 + 0.0000002, 12);
    // Lambda bills each started millisecond.
    expect(lambdaUsd(0.2, 1024)).toBeCloseTo(0.001 * 0.0000166667 + 0.0000002, 15);
  });

  it("stores the record under the key the Python steps use, with the amount in the key", () => {
    const key = costKey("doc1-1", "render", lambdaUsd(300_000, 10_240));
    expect(key).toMatch(/^costs\/doc1-1\/render\/[0-9a-f]{32}\/0\.0500003$/);
    expect(costKey("doc1-1", "render", 0.0000002)).toMatch(/\/0\.0000002$/);
    expect(costKey("a", "render", 1)).not.toBe(costKey("a", "render", 1));
  });

  it("adds up recorded spend from the keys alone", () => {
    expect(recordedUsd(["costs/a/script/x/0.25", "costs/b/plan/y/0.5", "costs/c/render/z/0.0500003"])).toBeCloseTo(
      0.8000003,
      12,
    );
    expect(recordedUsd([])).toBe(0);
  });

  it("refuses to render when the worst case would pass the spend limit", () => {
    expect(() => guardSpend(48.9, 0.2, 49)).toThrow(SpendLimitExceeded);
    expect(() => guardSpend(48.9, 0.2, 49)).toThrow(expect.objectContaining({ name: "SpendLimitExceeded" }));
    expect(() => guardSpend(48, 0.2, 49)).not.toThrow();
  });
});

describe("render media", () => {
  it("downloads every narration slot and every scene image the props name, once each", () => {
    const props = {
      audio: [
        { src: "videos/v/audio/a.mp3", from: 0, frames: 10 },
        { src: "videos/v/audio/b.mp3", from: 10, frames: 10 },
      ],
      shots: [
        { kind: "image", image: "videos/v/scene-1.png" },
        { kind: "card", card: {} },
        { kind: "image", image: "videos/v/scene-1.png" },
      ],
    };
    expect(mediaKeys(props)).toEqual(["videos/v/audio/a.mp3", "videos/v/audio/b.mp3", "videos/v/scene-1.png"]);
  });
});
