import { useEffect, useState } from "react";
import { ApiFailure, type GenerationStatus } from "../api";
import { useApi } from "../session";

const POLL_MILLISECONDS = 5_000;
// One minute of failures in a row. The workflow keeps running, so a reload can pick it up again.
const MAX_FAILED_POLLS = 12;
const MAX_MISSING_POLLS = 3;

const STEP_LABELS: Record<string, string> = {
  Extract: "Reading the document",
  Plan: "Planning the series",
  Script: "Writing the script",
  Illustrate: "Drawing the illustrations",
  Maps: "Drawing the concept maps",
  Narrate: "Recording the narration",
  Render: "Rendering the video",
  StoreMetadata: "Saving the video",
};

function failureText(generation: GenerationStatus): string {
  if (generation.message) return generation.message;
  if (generation.error === "SpendLimitExceeded") return "The spend limit was reached, so the generation stopped.";
  if (generation.status === "FAILED") return `The generation failed (${generation.error ?? "unknown error"}).`;
  return "The generation stopped before it finished.";
}

export function ProgressPage({ generationId }: { generationId: string }) {
  const api = useApi();
  const [generation, setGeneration] = useState<GenerationStatus | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    let failedPolls = 0;

    async function poll() {
      try {
        const answer = await api<GenerationStatus>(`/generations/${generationId}`);
        if (!active) return;
        setGeneration(answer);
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
  const done = generation?.status === "SUCCEEDED";
  const stopped = generation && !running && !done;
  return (
    <section>
      <h2>{done ? "Done" : stopped ? "Generation stopped" : error ? "Progress unavailable" : "Generating videos"}</h2>
      {running && <p role="status">{STEP_LABELS[generation.step ?? ""] ?? "Working"}</p>}
      {running && generation.videos_total !== null && (
        <p>
          {generation.videos.length} of {generation.videos_total} videos ready
        </p>
      )}
      {stopped && <p role="alert">{failureText(generation)}</p>}
      {error && <p role="alert">{error}</p>}
      {generation && generation.videos.length > 0 && (
        <ul>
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
