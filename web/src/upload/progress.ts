import type { GenerationStatus, Progress, ProgressStep } from "../api";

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
  if (step.state === "failed" || step.state === "stopped") return `${name} · ${step.message}`;
  const extra = step.message.startsWith(`${step.label}, `) ? step.message.slice(step.label.length + 2) : "";
  return extra ? `${name} · ${extra}` : name;
}

/** A poll without progress, such as a throttled read, keeps the last one on screen. */
export function nextProgress(previous: Progress | null, answer: GenerationStatus): Progress | null {
  return answer.progress ?? previous;
}
