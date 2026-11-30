import { useState } from "react";
import type { VideoSummary } from "../api";
import { formatCost, formatDuration } from "../format";
import { Icon } from "../Icon";
import { StateCard, TryAgain } from "../Notice";
import { useLoaded } from "../session";

interface VideoDetails extends VideoSummary {
  transcript: string;
  video_url: string;
}

export function PlayerPage({ videoId }: { videoId: string }) {
  const { data: video, failure, reload } = useLoaded<VideoDetails>(`/videos/${videoId}`);
  // The video's signed link can expire; reloading the details signs a fresh one.
  const [failedUrl, setFailedUrl] = useState("");

  const back = (
    <a className="back" href="#/">
      <Icon name="arrow-left" />
      All videos
    </a>
  );
  if (failure?.status === 404)
    return (
      <div className="page player-page">
        {back}
        {/* The API answers 404 both for an unknown video and for one still in production. */}
        <StateCard icon="video-off" title="This video is not available" detail="It may still be in production, or the link is wrong.">
          <a className="button primary" href="#/">
            <Icon name="arrow-left" />
            Back to all videos
          </a>
        </StateCard>
      </div>
    );
  if (failure)
    return (
      <div className="page player-page">
        {back}
        <StateCard icon="circle-alert" tone="error" title="The video could not be loaded." detail="Check the connection and try again.">
          <TryAgain onClick={reload} />
        </StateCard>
      </div>
    );
  if (!video)
    return (
      <div className="page player-page">
        {back}
        <p className="status-line loading-line">
          <Icon name="loader-circle" className="spin" />
          <span role="status">Loading the video</span>
        </p>
        <div className="placeholder placeholder-video" aria-hidden="true" />
      </div>
    );
  const unplayable = failedUrl === video.video_url;
  return (
    <article className="page player-page">
      {back}
      <h2>{video.title}</h2>
      <p className="details">
        Part {video.position} of {video.total}
        {" · "}
        <span>{video.document_name}</span>
        {" · "}
        <span>{formatDuration(video.duration_seconds)}</span>
        {" · "}
        Cost <span>{formatCost(video.cost_usd)}</span>
      </p>
      <div className="video-frame">
        <video
          key={video.video_url}
          controls
          playsInline
          aria-label={video.title}
          src={video.video_url}
          onError={() => setFailedUrl(video.video_url)}
        />
        {unplayable && (
          <div role="alert" className="video-failed">
            <Icon name="circle-alert" className="video-failed-icon" />
            <p className="video-failed-title">The video could not play.</p>
            <p>Its link may have expired.</p>
            <TryAgain onClick={reload} label="Reload the video" />
          </div>
        )}
      </div>
      <h3>Transcript</h3>
      <p className="transcript" lang="es">
        {video.transcript}
      </p>
    </article>
  );
}
