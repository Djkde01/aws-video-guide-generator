import type { GenerationStatus, Progress, ProgressStep } from "../api";
import type { IconName } from "../Icon";

/** Seconds from the start to the stop, or to now while it runs. */
export function elapsedSeconds(startedAt: string | undefined, stoppedAt: string | undefined, now: number): number | null {
  if (!startedAt) return null;
  const end = stoppedAt ? Date.parse(stoppedAt) : now;
  return Math.max(0, Math.floor((end - Date.parse(startedAt)) / 1000));
}

/** "3/4" when the score holds numbers met and total; nothing for any other shape. */
export function scoreText(evaluator: ProgressStep["evaluator"]): string | null {
  const score = evaluator?.score as { met?: unknown; total?: unknown } | null | undefined;
  if (typeof score !== "object" || score === null) return null;
  const { met, total } = score;
  return typeof met === "number" && typeof total === "number" ? `${met}/${total}` : null;
}

const STATE_NAMES: Record<ProgressStep["state"], string> = {
  done: "Done",
  running: "Running",
  pending: "Pending",
  failed: "Failed",
  stopped: "Stopped",
};

/** The state in words, so it never rests on color, then what the message adds to the label. */
export function stepDetail(step: ProgressStep): string {
  const name = STATE_NAMES[step.state] ?? step.state;
  // A failed or stopped step's message quotes the workflow's error name, which means nothing to a viewer.
  if (step.state === "failed" || step.state === "stopped") return name;
  const extra = step.message.startsWith(`${step.label}, `) ? step.message.slice(step.label.length + 2) : "";
  return extra ? `${name} · ${extra}` : name;
}

/**
 * A poll without progress, such as a throttled read, keeps the last one on screen while the run
 * goes on. Once it stopped, no poll follows, so a kept progress would show a running step beside
 * the final status: the page falls back to the view without progress.
 */
export function nextProgress(previous: Progress | null, answer: GenerationStatus): Progress | null {
  return answer.progress ?? (answer.status === "RUNNING" ? previous : null);
}

export interface StopReason {
  kind: "rejected" | "spend" | "failed" | "timeout";
  heading: string;
  icon: IconName;
  title: string;
  detail: string;
}

const STEP_FAILURES: Record<string, string> = {
  ingest: "The document could not be read",
  plan: "The series could not be planned",
  script: "The script could not be written",
  narrate: "The narration could not be recorded",
  assemble: "The scenes could not be assembled",
  render: "The video could not be rendered",
  concat: "The video could not be joined",
};

const FINISHED_STILL_AVAILABLE = "Videos that finished are still available.";

/** Why a generation stopped, in plain words. Only DocumentRejected's message is written for people. */
export function stopReason(generation: GenerationStatus, progress: Progress | null): StopReason {
  if (generation.error === "DocumentRejected") {
    return {
      kind: "rejected",
      heading: "We could not read this document",
      icon: "file-x",
      title: generation.message || "The document could not be read.",
      detail: "Upload a PDF with selectable text, or a TXT or MD file.",
    };
  }
  if (generation.error === "SpendLimitExceeded") {
    return {
      kind: "spend",
      heading: "Generation stopped",
      icon: "circle-dollar-sign",
      title: "The spend limit for this demo was reached, so the generation stopped.",
      detail: "No new videos can be made until the limit is raised. Videos already made still play.",
    };
  }
  if (generation.status === "TIMED_OUT" || generation.status === "ABORTED") {
    return {
      kind: "timeout",
      heading: "Generation stopped",
      icon: "timer-off",
      title: "The generation took too long, so it was stopped.",
      detail: FINISHED_STILL_AVAILABLE,
    };
  }
  // Only a step the API marked failed: with several videos it marks steps stopped, since it cannot
  // tell which one failed, and naming the first of them would blame the wrong step.
  const failed = progress?.steps.find((step) => step.state === "failed");
  const sentence = STEP_FAILURES[failed?.step ?? ""];
  return {
    kind: "failed",
    heading: "Generation stopped",
    icon: "circle-alert",
    title: sentence ? `${sentence}, so the generation stopped.` : "A step failed, so the generation stopped.",
    detail: FINISHED_STILL_AVAILABLE,
  };
}

export interface Polling {
  failed: number;
  missing: number;
}

export type PollOutcome = "answered" | "missing" | "failed";

export const FRESH_POLLING: Polling = { failed: 0, missing: 0 };
// Polls run 2 seconds apart: lost after about 6 seconds, given up after a minute.
const LOST_AFTER_POLLS = 3;
const MAX_FAILED_POLLS = 30;
// About ten seconds, because the API's lookup of a new generation is eventually consistent.
const MAX_MISSING_POLLS = 5;

/** Counts the failures in a row; one answer clears them. */
export function afterPoll(polling: Polling, outcome: PollOutcome): Polling {
  if (outcome === "answered") return FRESH_POLLING;
  if (outcome === "missing") return { ...polling, missing: polling.missing + 1 };
  return { ...polling, failed: polling.failed + 1 };
}

/** "lost" keeps polling; "gave-up" and "not-found" stop until the viewer tries again. */
export function connection(polling: Polling): "ok" | "lost" | "gave-up" | "not-found" {
  if (polling.missing >= MAX_MISSING_POLLS) return "not-found";
  if (polling.failed >= MAX_FAILED_POLLS) return "gave-up";
  return polling.failed >= LOST_AFTER_POLLS ? "lost" : "ok";
}
