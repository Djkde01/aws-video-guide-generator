import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { GenerationStatus, Progress, ProgressStep } from "../api";
import { elapsedSeconds, nextProgress, scoreText, stepDetail } from "./progress";
import { ProgressView } from "./ProgressPage";

const step = (fields: Partial<ProgressStep>): ProgressStep => ({
  step: "narrate",
  label: "Recording the narration",
  state: "running",
  message: "Recording the narration",
  ...fields,
});

const RUNNING: Progress = {
  percent: 44,
  step: "narrate",
  message: "Recording the narration, video 2 of 2",
  steps: [
    step({ step: "plan", label: "Planning the series", state: "done", message: "Done", evaluator: { passed: true, score: { met: 3, total: 4 } } }),
    step({}),
    step({ step: "render", label: "Rendering the video", message: "Rendering the video, 2 of 4 chunks done" }),
  ],
  videos: [
    {
      video_id: `${"a".repeat(32)}-1`,
      title: "Primera parte",
      position: 1,
      percent: 60,
      step: "render",
      message: "Rendering the video, 2 of 4 chunks done",
      steps: [step({ step: "script", label: "Writing the script", state: "done", message: "Done", evaluator: { passed: true, score: null } })],
    },
  ],
};

const generation = (fields: Partial<GenerationStatus>): GenerationStatus => ({
  status: "RUNNING",
  videos_total: null,
  videos: [],
  started_at: "2026-11-28T10:00:00+00:00",
  ...fields,
});

const view = (fields: Partial<GenerationStatus>, progress: Progress | null, now = Date.parse("2026-11-28T10:02:27Z")) =>
  renderToString(<ProgressView generation={generation(fields)} progress={progress} now={now} error="" />);

describe("elapsedSeconds", () => {
  it("counts from the start to now while running", () => {
    expect(elapsedSeconds("2026-11-28T10:00:00+00:00", undefined, Date.parse("2026-11-28T10:02:27Z"))).toBe(147);
  });

  it("stops at the stop time", () => {
    expect(elapsedSeconds("2026-11-28T10:00:00+00:00", "2026-11-28T10:01:00+00:00", Date.parse("2026-11-28T11:00:00Z"))).toBe(60);
  });

  it("has nothing to count without a start, and never goes below zero", () => {
    expect(elapsedSeconds(undefined, undefined, 0)).toBeNull();
    expect(elapsedSeconds("2026-11-28T10:00:05+00:00", undefined, Date.parse("2026-11-28T10:00:00Z"))).toBe(0);
  });
});

describe("scoreText", () => {
  it("shows a score with numeric met and total", () => {
    expect(scoreText({ passed: true, score: { met: 3, total: 4 } })).toBe("3/4");
  });

  it("shows nothing for any other score", () => {
    for (const score of [null, undefined, 7, "3/4", { met: "3", total: 4 }, { met: 3 }]) {
      expect(scoreText({ passed: true, score })).toBeNull();
    }
    expect(scoreText(null)).toBeNull();
    expect(scoreText(undefined)).toBeNull();
  });
});

describe("stepDetail", () => {
  it("names the state, and the message when it says more than the label", () => {
    expect(stepDetail(step({ state: "done", message: "Done" }))).toBe("Done");
    expect(stepDetail(step({ state: "pending", message: "Waiting" }))).toBe("Pending");
    expect(stepDetail(step({}))).toBe("Running");
    expect(
      stepDetail(step({ label: "Rendering the video", message: "Rendering the video, 2 of 4 chunks done" })),
    ).toBe("Running · 2 of 4 chunks done");
    expect(stepDetail(step({ state: "failed", message: "Recording the narration failed (ValueError)" }))).toBe(
      "Failed · Recording the narration failed (ValueError)",
    );
  });
});

describe("nextProgress", () => {
  it("keeps the last progress when a poll has none", () => {
    expect(nextProgress(RUNNING, generation({ progress: null }))).toBe(RUNNING);
    expect(nextProgress(RUNNING, generation({}))).toBe(RUNNING);
  });

  it("takes a new progress", () => {
    const next = { ...RUNNING, percent: 50 };
    expect(nextProgress(RUNNING, generation({ progress: next }))).toBe(next);
  });
});

describe("ProgressView", () => {
  it("shows the estimated percent on a progress bar, the elapsed time, the message and the steps", () => {
    const html = view({}, RUNNING);
    expect(html).toContain("About 44%");
    expect(html).toContain("estimated");
    expect(html).toMatch(/role="progressbar"[^>]*aria-valuenow="44"/);
    expect(html).toContain("Elapsed 2:27");
    expect(html).toContain("Recording the narration, video 2 of 2");
    expect(html).toContain("Planning the series");
    expect(html).toContain("Plan 3/4");
    expect(html).toContain("Running · 2 of 4 chunks done");
  });

  it("shows no score while the score is null", () => {
    expect(view({}, RUNNING)).not.toContain("Script ");
  });

  it("is not done at 100 percent while the status still runs", () => {
    const html = view({}, { ...RUNNING, percent: 100 });
    expect(html).toContain("About 100%");
    expect(html).not.toContain("<h2>Done</h2>");
  });

  it("is done only when the status succeeded", () => {
    expect(view({ status: "SUCCEEDED", stopped_at: "2026-11-28T10:09:00+00:00" }, { ...RUNNING, percent: 100 })).toContain("<h2>Done</h2>");
  });

  it("shows no percent and no bar once stopped, with the failed step and the error", () => {
    const failed: Progress = {
      ...RUNNING,
      percent: null,
      message: "Recording the narration failed (ValueError)",
      steps: [step({ state: "failed", message: "Recording the narration failed (ValueError)" })],
      videos: [{ ...RUNNING.videos[0], percent: null }],
    };
    const html = view({ status: "FAILED", error: "ValueError", stopped_at: "2026-11-28T10:01:00+00:00" }, failed);
    expect(html).not.toContain("progressbar");
    expect(html).not.toContain("About");
    expect(html).toContain("Generation stopped");
    expect(html).toContain("Failed · Recording the narration failed (ValueError)");
    expect(html).toContain("The generation failed (ValueError).");
    expect(html).toContain("Elapsed 1:00");
  });

  it("falls back to the workflow step without a progress", () => {
    const html = view({ step: "Narrate", started_at: undefined }, null);
    expect(html).toContain("Generating videos");
    expect(html).toContain("Recording the narration");
    expect(html).not.toContain("progressbar");
    expect(html).not.toContain("Elapsed");
  });
});
