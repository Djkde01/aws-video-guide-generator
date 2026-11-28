import { useState } from "react";
import type { VideoSummary } from "../api";
import { formatCost, formatDuration } from "../format";
import { Icon } from "../Icon";
import { useLoaded } from "../session";

interface VideoDetails extends VideoSummary {
  transcript: string;
  video_url: string;
}

export function PlayerPage({ videoId }: { videoId: string }) {
  const { data: video, error } = useLoaded<VideoDetails>(`/videos/${videoId}`);
  const [unplayable, setUnplayable] = useState(false);

  const back = (
    <a className="back" href="#/">
      <Icon name="arrow-left" />
      All videos
    </a>
  );
  if (error)
    return (
      <div className="page player-page">
        {back}
        <p role="alert" className="alert">
          <Icon name="circle-alert" />
          {error}
        </p>
      </div>
    );
  if (!video)
    return (
      <p role="status" className="page muted">
        Loading the video
      </p>
    );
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
      <video
        controls
        playsInline
        aria-label={video.title}
        src={video.video_url}
        onError={() => setUnplayable(true)}
      />
      {unplayable && (
        <p role="alert" className="alert">
          <Icon name="circle-alert" />
          The video could not load. Its link may have expired. Reload the page.
        </p>
      )}
      <h3>Transcript</h3>
      <p className="transcript" lang="es">
        {video.transcript}
      </p>
    </article>
  );
}
