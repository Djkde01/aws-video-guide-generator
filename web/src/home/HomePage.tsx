import type { VideoSummary } from "../api";
import { formatCost, formatDuration } from "../format";
import { useLoaded } from "../session";
import { groupByDocument } from "./group";

export function HomePage() {
  const { data, error } = useLoaded<{ videos: VideoSummary[] }>("/videos");

  if (error) return <p role="alert">{error}</p>;
  if (!data) return <p role="status">Loading the videos</p>;
  return (
    <>
      <p>
        <a href="#/new">New videos</a>
      </p>
      {data.videos.length === 0 && <p>No videos yet.</p>}
      {groupByDocument(data.videos).map((group) => (
        <section key={group.documentId} aria-labelledby={group.documentId}>
          <h2 id={group.documentId}>{group.documentName}</h2>
          <ul>
            {group.videos.map((video) => (
              <li key={video.video_id}>
                <a href={`#/videos/${video.video_id}`}>{video.title}</a>
                <span className="details">
                  {" · "}
                  {formatDuration(video.duration_seconds)}
                  {" · "}
                  {formatCost(video.cost_usd)}
                </span>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}
