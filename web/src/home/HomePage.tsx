import type { VideoSummary } from "../api";
import { formatCost, formatDuration } from "../format";
import { Icon } from "../Icon";
import { StateCard, TryAgain } from "../Notice";
import { useLoaded } from "../session";
import { groupByDocument } from "./group";

/** Placeholder rows in the list's shape, while the videos load. */
function Placeholder() {
  const row = (width: string) => (
    <div className="placeholder-row">
      <span className="placeholder placeholder-thumb" />
      <span className="placeholder-text">
        <span className="placeholder" style={{ width }} />
        <span className="placeholder placeholder-short" />
      </span>
      <span className="placeholder placeholder-details" />
    </div>
  );
  return (
    <div className="placeholder-list" aria-hidden="true">
      <span className="placeholder placeholder-heading" />
      {row("35rem")}
      {row("27.5rem")}
      <span className="placeholder placeholder-heading" />
      {row("35rem")}
    </div>
  );
}

export function HomePage() {
  const { data, failure, reload } = useLoaded<{ videos: VideoSummary[] }>("/videos");

  return (
    <div className="page home-page">
      <div className="title-row">
        <h2>Your videos</h2>
        <a className="button primary" href="#/new">
          <Icon name="plus" />
          New videos
        </a>
      </div>
      {failure && (
        <StateCard
          icon="circle-alert"
          tone="error"
          level={3}
          title="The videos could not be loaded."
          detail="Check the connection and try again."
        >
          <TryAgain onClick={reload} />
        </StateCard>
      )}
      {!failure && !data && (
        <>
          <p className="status-line loading-line">
            <Icon name="loader-circle" className="spin" />
            <span role="status">Loading the videos</span>
          </p>
          <Placeholder />
        </>
      )}
      {data && !failure && <VideoGroups videos={data.videos} />}
    </div>
  );
}

function VideoGroups({ videos }: { videos: VideoSummary[] }) {
  return (
    <>
      {videos.length === 0 && (
        <div className="card empty">
          <p className="empty-title">No videos yet.</p>
          <p className="muted">Upload a document with New videos to start.</p>
        </div>
      )}
      {groupByDocument(videos).map((group) => (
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
    </>
  );
}
