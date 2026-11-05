import { useState } from "react";
import type { VideoSummary } from "../api";
import { formatCost, formatDuration } from "../format";
import { useLoaded } from "../session";

interface VideoDetails extends VideoSummary {
  transcript: string;
  video_url: string;
}

export function PlayerPage({ videoId }: { videoId: string }) {
  const { data: video, error } = useLoaded<VideoDetails>(`/videos/${videoId}`);
  const [unplayable, setUnplayable] = useState(false);

  if (error) return <p role="alert">{error}</p>;
  if (!video) return <p role="status">Loading the video</p>;
  return (
    <article>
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
      {unplayable && <p role="alert">The video could not load. Its link may have expired. Reload the page.</p>}
      <h3>Transcript</h3>
      <p className="transcript" lang="es">{video.transcript}</p>
    </article>
  );
}
