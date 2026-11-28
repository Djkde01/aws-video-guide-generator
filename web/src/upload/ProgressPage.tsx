import { useEffect, useState } from "react";
import { ApiFailure, type GenerationStatus, type Progress, type ProgressStep, type VideoProgress } from "../api";
import { formatDuration } from "../format";
import { Icon, type IconName } from "../Icon";
import { useApi } from "../session";
import { elapsedSeconds, nextProgress, scoreText, stepDetail } from "./progress";
import stepLabels from "./step-labels.json";

const POLL_MILLISECONDS = 2_000;
// One minute of failures in a row. The workflow keeps running, so a reload can pick it up again.
const MAX_FAILED_POLLS = 60_000 / POLL_MILLISECONDS;
// About ten seconds, because the API's lookup of a new generation is eventually consistent.
const MAX_MISSING_POLLS = 5;

// One label per task state of the workflow; an infra test fails when the two drift apart.
const STEP_LABELS: Record<string, string> = stepLabels;

const STEP_ICONS: Record<string, IconName> = {
  ingest: "file-text",
  plan: "sparkles",
  script: "file-text",
  narrate: "mic",
  assemble: "clapperboard",
  render: "clapperboard",
  concat: "clapperboard",
};

const STATE_ICONS: Record<ProgressStep["state"], IconName> = {
  done: "circle-check",
  running: "loader-circle",
  pending: "circle-dashed",
  failed: "circle-x",
  stopped: "circle-x",
};

function failureText(generation: GenerationStatus): string {
  if (generation.message) return generation.message;
  if (generation.error === "SpendLimitExceeded") return "The spend limit was reached, so the generation stopped.";
  if (generation.status === "FAILED") return `The generation failed (${generation.error ?? "unknown error"}).`;
  return "The generation stopped before it finished.";
}

function Score({ name, step }: { name: string; step?: ProgressStep }) {
  const score = scoreText(step?.evaluator);
  return score ? <span className="score">{`${name} ${score}`}</span> : null;
}

function Bar({ value, label, small }: { value: number; label: string; small?: boolean }) {
  return (
    <div
      className={small ? "bar bar-small" : "bar"}
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={value}
      aria-valuetext={`About ${value}%, estimated`}
    >
      <div className="bar-fill" style={{ width: `${value}%` }} />
    </div>
  );
}

function StepRow({ step }: { step: ProgressStep }) {
  const name = step.step.charAt(0).toUpperCase() + step.step.slice(1);
  return (
    <li className={`step step-${step.state}`}>
      <Icon name={STATE_ICONS[step.state] ?? "circle-dashed"} className="step-icon" />
      <div className="step-text">
        <span className="step-label">{step.label}</span>
        <span className="step-detail">{stepDetail(step)}</span>
      </div>
      <Score name={name} step={step} />
    </li>
  );
}

function VideoCard({ video, total, ready, stopped }: { video: VideoProgress; total: number; ready: boolean; stopped: boolean }) {
  const percent = stopped ? null : video.percent;
  return (
    <li className={ready ? "card video-card ready" : "card video-card"}>
      <div className="video-card-top">
        <span className="eyebrow">{`Video ${video.position} of ${total}`}</span>
        <Score name="Script" step={video.steps.find((step) => step.step === "script")} />
      </div>
      <p className="video-card-title">{video.title}</p>
      {percent !== null && <Bar value={percent} label={`Video ${video.position} progress`} small />}
      <div className="video-card-meta">
        <span className="muted">{percent === null ? video.message : `${percent}% · ${video.message}`}</span>
        {ready && (
          <a className="watch" href={`#/videos/${video.video_id}`} aria-label={`Watch ${video.title}`}>
            Watch <Icon name="play" />
          </a>
        )}
      </div>
    </li>
  );
}

interface ViewProps {
  generation: GenerationStatus | null;
  progress: Progress | null;
  now: number;
  error: string;
}

export function ProgressView({ generation, progress, now, error }: ViewProps) {
  const running = !generation || generation.status === "RUNNING";
  const done = generation?.status === "SUCCEEDED";
  const stopped = Boolean(generation) && !running && !done;
  // Finished only on the status: the percent can read 100 while the last stage still writes.
  const percent = running ? (progress?.percent ?? null) : null;
  const barValue = stopped || !progress ? null : done ? 100 : percent;
  const elapsed = generation ? elapsedSeconds(generation.started_at, generation.stopped_at, now) : null;
  const ready = new Set(generation?.videos.map((video) => video.video_id));

  let message = "";
  let messageIcon: IconName = "loader-circle";
  if (progress) {
    message = progress.message;
    messageIcon = stopped ? "circle-x" : done ? "circle-check" : (STEP_ICONS[progress.step ?? ""] ?? "loader-circle");
  } else if (generation && running) {
    // An older backend reports only the workflow's step.
    message = STEP_LABELS[generation.step ?? ""] ?? "Working";
  }

  return (
    <section className="page progress-page">
      <div className="overall">
        <div className="overall-top">
          <div className="overall-title">
            <h2>{done ? "Done" : stopped ? "Generation stopped" : percent !== null ? `About ${percent}%` : "Generating videos"}</h2>
            {percent !== null && <span className="estimate">estimated</span>}
          </div>
          {elapsed !== null && (
            <p className="elapsed">
              <Icon name="timer" />
              <span>{`Elapsed ${formatDuration(elapsed)}`}</span>
            </p>
          )}
        </div>
        {barValue !== null && <Bar value={barValue} label="Estimated progress" />}
        {message && (
          <p className={stopped ? "current-message failed" : "current-message"}>
            <Icon name={messageIcon} />
            <span role="status">{message}</span>
          </p>
        )}
        {!progress && running && generation && generation.videos_total !== null && (
          <p>
            {generation.videos.length} of {generation.videos_total} videos ready
          </p>
        )}
        {generation && stopped && (
          <p role="alert" className="alert">
            <Icon name="circle-alert" />
            {failureText(generation)}
          </p>
        )}
        {error && (
          <p role="alert" className="alert">
            <Icon name="circle-alert" />
            {error}
          </p>
        )}
      </div>

      {progress && (
        <div className="progress-columns">
          <ol className="card steps" aria-label="Steps">
            {progress.steps.map((step) => (
              <StepRow key={step.step} step={step} />
            ))}
          </ol>
          {progress.videos.length > 0 && (
            <div className="videos">
              <h3 id="videos-title">Videos</h3>
              <ul aria-labelledby="videos-title">
                {progress.videos.map((video) => (
                  <VideoCard
                    key={video.video_id}
                    video={video}
                    total={progress.videos.length}
                    ready={ready.has(video.video_id)}
                    stopped={stopped}
                  />
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {!progress?.videos.length && generation && generation.videos.length > 0 && (
        <ul className="ready-links">
          {generation.videos.map((video) => (
            <li key={video.video_id}>
              <a href={`#/videos/${video.video_id}`}>{video.title}</a>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function ProgressPage({ generationId }: { generationId: string }) {
  const api = useApi();
  const [generation, setGeneration] = useState<GenerationStatus | null>(null);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [error, setError] = useState("");
  const [now, setNow] = useState(Date.now);

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    let failedPolls = 0;

    async function poll() {
      try {
        const answer = await api<GenerationStatus>(`/generations/${generationId}`);
        if (!active) return;
        setGeneration(answer);
        setProgress((previous) => nextProgress(previous, answer));
        setNow(Date.now());
        failedPolls = 0;
        if (answer.status !== "RUNNING") return;
      } catch (failure) {
        if (!active) return;
        failedPolls += 1;
        // The API's lookup is eventually consistent, so a new generation can briefly read as missing.
        if (failure instanceof ApiFailure && failure.status === 404 && failedPolls >= MAX_MISSING_POLLS) {
          setError(failure.message);
          return;
        }
        if (failedPolls >= MAX_FAILED_POLLS) {
          setError("Progress could not be read. The generation may still be running. Reload the page to try again.");
          return;
        }
      }
      timer = setTimeout(poll, POLL_MILLISECONDS);
    }

    poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [api, generationId]);

  const running = generation?.status === "RUNNING";
  useEffect(() => {
    if (!running) return;
    const ticker = setInterval(() => setNow(Date.now()), 1_000);
    return () => clearInterval(ticker);
  }, [running]);

  return <ProgressView generation={generation} progress={progress} now={now} error={error} />;
}
