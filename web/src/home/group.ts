import type { VideoSummary } from "../api";

export interface DocumentGroup {
  documentId: string;
  documentName: string;
  videos: VideoSummary[];
}

/** Keeps the documents in the order they arrive, and each one's videos in series order. */
export function groupByDocument(videos: VideoSummary[]): DocumentGroup[] {
  const groups = new Map<string, DocumentGroup>();
  for (const video of videos) {
    const group = groups.get(video.document_id) ?? {
      documentId: video.document_id,
      documentName: video.document_name,
      videos: [],
    };
    group.videos.push(video);
    groups.set(video.document_id, group);
  }
  for (const group of groups.values()) group.videos.sort((a, b) => a.position - b.position);
  return [...groups.values()];
}
