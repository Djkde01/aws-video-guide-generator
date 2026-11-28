import type { VideoSummary } from "../api";
import { formatCost, formatDuration } from "../format";
import { Icon } from "../Icon";
import { useLoaded } from "../session";
import { groupByDocument } from "./group";

export function HomePage() {
  const { data, error } = useLoaded<{ videos: VideoSummary[] }>("/videos");

  if (error)
    return (
      <p role="alert" className="page alert">
        <Icon name="circle-alert" />
        {error}
      </p>
    );
  if (!data)
    return (
      <p role="status" className="page muted">
        Loading the videos
      </p>
    );
  return (
    <div className="page home-page">
      <div className="title-row">
        <h2>Your videos</h2>
        <a className="button primary" href="#/new">
          <Icon name="plus" />
          New videos
        </a>
      </div>
      {data.videos.length === 0 && (
        <div className="card empty">
          <p className="empty-title">No videos yet.</p>
          <p className="muted">Upload a document with New videos to start.</p>
        </div>
      )}
      {groupByDocument(data.videos).map((group) => (
        <section key={group.documentId} className="group" aria-labelledby={group.documentId}>
          <h3 id={group.documentId} className="document-name">
            <Icon name="file-text" />
            {group.documentName}
          </h3>
          <ul className="card video-list">
            {group.videos.map((video) => (
              <li key={video.video_id} className="video-row">
                <span className="thumb">
                  <Icon name="play" />
                </span>
                <span className="video-row-text">
                  {/* The link covers the whole row, and its name stays the title. */}
                  <a className="row-link" href={`#/videos/${video.video_id}`}>
                    {video.title}
                  </a>
                  <span className="muted">{`Part ${video.position} of ${video.total}`}</span>
                </span>
                <span className="details">
                  {formatDuration(video.duration_seconds)}
                  {" · "}
                  {formatCost(video.cost_usd)}
                </span>
                <Icon name="chevron-right" className="muted" />
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
