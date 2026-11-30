import { useEffect, useRef, useState } from "react";
import { ApiFailure, type GenerationStatus, type Progress, type ProgressStep, type VideoProgress } from "../api";
import { formatDuration } from "../format";
import { Icon, type IconName } from "../Icon";
import { Callout, StateCard, TryAgain } from "../Notice";
import { useApi } from "../session";
import {
  afterPoll,
  connection,
  elapsedSeconds,
  FRESH_POLLING,
  nextProgress,
  type PollOutcome,
  scoreText,
  stepDetail,
  stopReason,
} from "./progress";
import stepLabels from "./step-labels.json";

const POLL_MILLISECONDS = 2_000;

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
  // Once stopped the API sends no percent; a finished video stays whole, the others say they stopped.
  const percent = stopped ? (ready ? 100 : null) : video.percent;
  const halted = stopped && !ready;
  return (
    <li className={ready ? "card video-card ready" : halted ? "card video-card halted" : "card video-card"}>
      <div className="video-card-top">
        <span className="eyebrow">{`Video ${video.position} of ${total}`}</span>
        <Score name="Script" step={video.steps.find((step) => step.step === "script")} />
      </div>
      <p className="video-card-title">{video.title}</p>
      {percent !== null && <Bar value={percent} label={`Video ${video.position} progress`} small />}
      <div className="video-card-meta">
        {halted ? (
          <span className="halted-label">
            <Icon name="circle-x" />
            Stopped
          </span>
        ) : (
          <span className="muted">{percent === null ? video.message : `${percent}% · ${video.message}`}</span>
        )}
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
  connection: ReturnType<typeof connection>;
  onRetry: () => void;
}

function StopNotice({ generation, progress }: { generation: GenerationStatus; progress: Progress | null }) {
  const reason = stopReason(generation, progress);
  return (
    <Callout icon={reason.icon} title={reason.title} detail={reason.detail}>
      {reason.kind !== "spend" && (
        <a className="button primary" href="#/new">
          <Icon name="upload" />
          {reason.kind === "rejected" ? "Upload another document" : "Upload the document again"}
        </a>
      )}
      {reason.kind !== "rejected" && (
        <a className="button secondary" href="#/">
          Go to your videos
        </a>
      )}
    </Callout>
  );
}

export function ProgressView({ generation, progress, now, connection: link, onRetry }: ViewProps) {
  if (link === "not-found") {
    return (
      <div className="page centered-page">
        <StateCard icon="search-x" title="This generation was not found" detail="The link may be wrong, or it is from an earlier day.">
          <a className="button primary" href="#/">
            <Icon name="arrow-right" />
            Go to your videos
          </a>
        </StateCard>
      </div>
    );
  }

  const running = !generation || generation.status === "RUNNING";
  const done = generation?.status === "SUCCEEDED";
  const stopped = Boolean(generation) && !running && !done;
  // While polls fail, the last answer stays on screen, dimmed and named as the last known one.
  const lost = running && (link === "lost" || link === "gave-up");
  // Finished only on the status: the percent can read 100 while the last stage still writes.
  const percent = running ? (progress?.percent ?? null) : null;
  const barValue = stopped || !progress ? null : done ? 100 : percent;
  const elapsed = generation ? elapsedSeconds(generation.started_at, generation.stopped_at, now) : null;
  const ready = new Set(generation?.videos.map((video) => video.video_id));
  const reason = generation && stopped ? stopReason(generation, progress) : null;

  let message = "";
  let messageIcon: IconName = "loader-circle";
  // On a stop the run's message quotes the workflow's error name, so the notice below says it instead.
  if (progress && !stopped) {
    message = progress.message;
    messageIcon = done ? "circle-check" : (STEP_ICONS[progress.step ?? ""] ?? "loader-circle");
  } else if (generation && running) {
    // An older backend reports only the workflow's step.
    message = STEP_LABELS[generation.step ?? ""] ?? "Working";
  }

  return (
    <section className={`page progress-page${lost ? " lost" : ""}${stopped ? " stopped" : ""}`}>
      {lost && (
        <Callout
          icon="wifi-off"
          tone="warn"
          title="Lost contact with the server. The generation may still be running."
          detail={
            // After giving up nothing polls again on its own, so the page says what will.
            link === "gave-up"
              ? "Press Try again to check now."
              : "Progress shows again when the connection is back."
          }
        >
          <TryAgain onClick={onRetry} />
        </Callout>
      )}
      <div className="overall">
        <div className="overall-top">
          <div className="overall-title">
            <h2>{done ? "Done" : reason ? reason.heading : percent !== null ? `About ${percent}%` : "Generating videos"}</h2>
            {percent !== null && <span className="estimate">estimated</span>}
          </div>
          {lost && percent !== null && (
            <p className="last-known">
              <Icon name="history" />
              Last known
            </p>
          )}
          {elapsed !== null && (
            <p className="elapsed">
              <Icon name="timer" />
              <span>{`Elapsed ${formatDuration(elapsed)}`}</span>
            </p>
          )}
        </div>
        {barValue !== null && <Bar value={barValue} label="Estimated progress" />}
        {message && (
          <p className="current-message">
            <Icon name={messageIcon} />
            <span role="status">{message}</span>
          </p>
        )}
        {!progress && running && generation && generation.videos_total !== null && (
          <p>
            {generation.videos.length} of {generation.videos_total} videos ready
          </p>
        )}
        {generation && stopped && <StopNotice generation={generation} progress={progress} />}
      </div>

      {progress && (
        <div className={progress.videos.length > 0 ? "progress-columns" : "progress-columns single"}>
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
  const [now, setNow] = useState(Date.now);
  // Failures in a row outlive a Try again, so one more failure after giving up stops again.
  const counts = useRef(FRESH_POLLING);
  const [polling, setPolling] = useState(FRESH_POLLING);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;

    async function poll() {
      let outcome: PollOutcome = "answered";
      let finished = false;
      try {
        const answer = await api<GenerationStatus>(`/generations/${generationId}`);
        if (!active) return;
        setGeneration(answer);
        setProgress((previous) => nextProgress(previous, answer));
        setNow(Date.now());
        finished = answer.status !== "RUNNING";
      } catch (failure) {
        if (!active) return;
        // The API's lookup is eventually consistent, so a new generation can briefly read as missing.
        outcome = failure instanceof ApiFailure && failure.status === 404 ? "missing" : "failed";
      }
      counts.current = afterPoll(counts.current, outcome);
      setPolling(counts.current);
      const state = connection(counts.current);
      if (finished || state === "not-found" || state === "gave-up") return;
      timer = setTimeout(poll, POLL_MILLISECONDS);
    }

    poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [api, generationId, attempt]);

  const running = generation?.status === "RUNNING";
  useEffect(() => {
    if (!running) return;
    const ticker = setInterval(() => setNow(Date.now()), 1_000);
    return () => clearInterval(ticker);
  }, [running]);

  const link = connection(polling);
  const lost = link === "lost" || link === "gave-up";
  // Back online, it asks at once instead of waiting for the next poll.
  useEffect(() => {
    if (!lost) return;
    const retry = () => setAttempt((count) => count + 1);
    window.addEventListener("online", retry);
    return () => window.removeEventListener("online", retry);
  }, [lost]);

  return (
    <ProgressView
      generation={generation}
      progress={progress}
      now={now}
      connection={link}
      onRetry={() => setAttempt((count) => count + 1)}
    />
  );
}
