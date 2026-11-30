import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { GenerationStatus, Progress, ProgressStep } from "../api";
import { afterPoll, connection, elapsedSeconds, FRESH_POLLING, nextProgress, scoreText, stepDetail, stopReason } from "./progress";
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

const view = (
  fields: Partial<GenerationStatus>,
  progress: Progress | null,
  now = Date.parse("2026-11-28T10:02:27Z"),
  link: ReturnType<typeof connection> = "ok",
) =>
  renderToString(
    <ProgressView generation={generation(fields)} progress={progress} now={now} connection={link} onRetry={() => {}} />,
  );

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
  });

  it("names a failed or stopped step's state only, never the workflow's error", () => {
    expect(stepDetail(step({ state: "failed", message: "Recording the narration failed (States.TaskFailed)" }))).toBe("Failed");
    expect(stepDetail(step({ state: "stopped", message: "Recording the narration stopped (States.TaskFailed)" }))).toBe("Stopped");
  });
});

describe("nextProgress", () => {
  it("keeps the last progress when a poll has none", () => {
    expect(nextProgress(RUNNING, generation({ progress: null }))).toBe(RUNNING);
    expect(nextProgress(RUNNING, generation({}))).toBe(RUNNING);
  });

  it("drops the last progress when a finished or failed run answers without one", () => {
    // Polling stops there, so a kept progress would show a running step beside the final status.
    expect(nextProgress(RUNNING, generation({ status: "SUCCEEDED", progress: null }))).toBeNull();
    expect(nextProgress(RUNNING, generation({ status: "FAILED", progress: null }))).toBeNull();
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

  it("shows no percent and no bar once stopped, with the failed step in plain words", () => {
    const failed: Progress = {
      ...RUNNING,
      percent: null,
      message: "Recording the narration failed (States.TaskFailed)",
      steps: [step({ state: "failed", message: "Recording the narration failed (States.TaskFailed)" })],
      videos: [{ ...RUNNING.videos[0], percent: null, message: "Recording the narration stopped (States.TaskFailed)" }],
    };
    const html = view({ status: "FAILED", error: "States.TaskFailed", stopped_at: "2026-11-28T10:01:00+00:00" }, failed);
    expect(html).not.toContain("progressbar");
    expect(html).not.toContain("About");
    expect(html).toContain("Generation stopped");
    expect(html).toContain("The narration could not be recorded, so the generation stopped.");
    expect(html).toContain("Videos that finished are still available.");
    expect(html).toContain("Upload the document again");
    expect(html).toContain("Go to your videos");
    expect(html).toContain("Stopped");
    expect(html).not.toContain("States.");
    expect(html).toContain("Elapsed 1:00");
  });

  it("keeps a finished video ready and playable once the generation stopped", () => {
    const id = RUNNING.videos[0].video_id;
    const stopped: Progress = { ...RUNNING, percent: null, videos: [{ ...RUNNING.videos[0], percent: null, message: "Ready" }] };
    const html = view({ status: "FAILED", error: "States.TaskFailed", videos: [{ video_id: id } as GenerationStatus["videos"][number]] }, stopped);
    expect(html).toContain("100% · Ready");
    expect(html).toContain(`href="#/videos/${id}"`);
  });

  it("keeps the last known percent, dimmed, while the connection is lost", () => {
    const html = view({}, RUNNING, undefined, "lost");
    expect(html).toContain("About 44%");
    expect(html).toContain("Last known");
    expect(html).toContain("Lost contact with the server. The generation may still be running.");
    expect(html).toContain("Progress shows again when the connection is back.");
    expect(html).toContain("Try again");
    expect(html).toMatch(/role="progressbar"[^>]*aria-valuenow="44"/);
    expect(view({}, RUNNING)).not.toContain("Last known");
  });

  it("says a generation was not found, with a way out", () => {
    const html = renderToString(
      <ProgressView generation={null} progress={null} now={0} connection="not-found" onRetry={() => {}} />,
    );
    expect(html).toContain("This generation was not found");
    expect(html).toContain("The link may be wrong, or it is from an earlier day.");
    expect(html).toContain('href="#/"');
  });

  it("falls back to the workflow step without a progress", () => {
    const html = view({ step: "Narrate", started_at: undefined }, null);
    expect(html).toContain("Generating videos");
    expect(html).toContain("Recording the narration");
    expect(html).not.toContain("progressbar");
    expect(html).not.toContain("Elapsed");
  });
});

describe("stopReason", () => {
  const stoppedAt = (name: string): Progress => ({ ...RUNNING, steps: [step({ step: name, state: "failed" })] });

  it("names the step that failed in plain words", () => {
    const sentences: Record<string, string> = {
      ingest: "The document could not be read",
      plan: "The series could not be planned",
      script: "The script could not be written",
      narrate: "The narration could not be recorded",
      assemble: "The scenes could not be assembled",
      render: "The video could not be rendered",
      concat: "The video could not be joined",
    };
    for (const [name, sentence] of Object.entries(sentences)) {
      const reason = stopReason(generation({ status: "FAILED", error: "States.TaskFailed" }), stoppedAt(name));
      expect(reason.kind).toBe("failed");
      expect(reason.heading).toBe("Generation stopped");
      expect(reason.title).toBe(`${sentence}, so the generation stopped.`);
      expect(reason.detail).toBe("Videos that finished are still available.");
    }
  });

  it("names no step when the run only says where it stopped", () => {
    // With several videos the API cannot tell which step failed, and marks steps stopped.
    const stopped: Progress = { ...RUNNING, steps: [step({ step: "script", state: "stopped" })] };
    const reason = stopReason(generation({ status: "FAILED", error: "Lambda.Unknown" }), stopped);
    expect(reason.title).toBe("A step failed, so the generation stopped.");
  });

  it("falls back to a plain sentence when no step is known", () => {
    const reason = stopReason(generation({ status: "FAILED", error: "Sandbox.Timedout" }), null);
    expect(reason.title).toBe("A step failed, so the generation stopped.");
  });

  it("shows the API's safe message for a rejected document, and what to upload instead", () => {
    const reason = stopReason(
      generation({ status: "FAILED", error: "DocumentRejected", message: "The PDF has no text layer. Scanned documents are not supported." }),
      stoppedAt("ingest"),
    );
    expect(reason).toMatchObject({
      kind: "rejected",
      heading: "We could not read this document",
      title: "The PDF has no text layer. Scanned documents are not supported.",
      detail: "Upload a PDF with selectable text, or a TXT or MD file.",
    });
  });

  it("names the spend limit", () => {
    expect(stopReason(generation({ status: "FAILED", error: "SpendLimitExceeded" }), stoppedAt("script"))).toMatchObject({
      kind: "spend",
      title: "The spend limit for this demo was reached, so the generation stopped.",
      detail: "No new videos can be made until the limit is raised. Videos already made still play.",
    });
  });

  it("says a timed out or aborted generation took too long", () => {
    for (const status of ["TIMED_OUT", "ABORTED"] as const) {
      expect(stopReason(generation({ status }), null)).toMatchObject({
        kind: "timeout",
        title: "The generation took too long, so it was stopped.",
        detail: "Videos that finished are still available.",
      });
    }
  });

  it("never quotes the workflow's error name", () => {
    for (const error of ["States.TaskFailed", "StageError", "ChunkMissing", "SpendLimitExceeded"]) {
      const reason = stopReason(generation({ status: "FAILED", error }), stoppedAt("render"));
      expect(JSON.stringify(reason)).not.toContain(error);
    }
  });
});

describe("polling", () => {
  const run = (...outcomes: Parameters<typeof afterPoll>[1][]) => outcomes.reduce(afterPoll, FRESH_POLLING);
  const times = <T,>(count: number, value: T): T[] => Array.from({ length: count }, () => value);

  it("is fine until three polls fail in a row, then lost", () => {
    expect(connection(run("failed", "failed"))).toBe("ok");
    expect(connection(run("failed", "failed", "failed"))).toBe("lost");
  });

  it("recovers as soon as one poll answers", () => {
    expect(connection(run("failed", "failed", "failed", "answered"))).toBe("ok");
    expect(run(...times(29, "failed" as const), "answered")).toEqual(FRESH_POLLING);
  });

  it("gives up after a minute of failed polls", () => {
    expect(connection(run(...times(29, "failed" as const)))).toBe("lost");
    expect(connection(run(...times(30, "failed" as const)))).toBe("gave-up");
  });

  it("calls a generation not found after five polls read it as missing", () => {
    expect(connection(run(...times(4, "missing" as const)))).toBe("ok");
    expect(connection(run(...times(5, "missing" as const)))).toBe("not-found");
  });
});
