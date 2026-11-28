export class ApiFailure extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

export interface VideoSummary {
  video_id: string;
  title: string;
  position: number;
  total: number;
  document_id: string;
  document_name: string;
  duration_seconds: number;
  cost_usd: string;
  created_at: string;
}

export interface ProgressStep {
  step: string;
  label: string;
  state: "done" | "running" | "pending" | "failed" | "stopped";
  message: string;
  // The score's shape is not final, so the page reads it defensively.
  evaluator?: { passed?: unknown; score?: unknown } | null;
  chunks?: { done: number; total: number };
}

export interface VideoProgress {
  video_id: string;
  title: string;
  position: number;
  percent: number | null;
  step: string | null;
  message: string;
  steps: ProgressStep[];
}

/** An estimate built from what the stages wrote; `percent` is null once the generation stopped. */
export interface Progress {
  percent: number | null;
  step: string | null;
  message: string;
  steps: ProgressStep[];
  videos: VideoProgress[];
}

export interface GenerationStatus {
  status: "RUNNING" | "SUCCEEDED" | "FAILED" | "TIMED_OUT" | "ABORTED";
  step?: string | null;
  error?: string;
  message?: string;
  videos_total: number | null;
  videos: VideoSummary[];
  // Older backends send neither; a throttled read sends a null progress for one poll.
  progress?: Progress | null;
  started_at?: string;
  stopped_at?: string;
}

interface UploadTicket {
  document_key: string;
  upload_url: string;
  fields: Record<string, string>;
}

const BASE_URL = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");

export async function apiRequest<T>(code: string, path: string, body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      method: body === undefined ? "GET" : "POST",
      headers: {
        "x-access-code": code,
        ...(body === undefined ? {} : { "content-type": "application/json" }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiFailure(0, "The server could not be reached. Check the connection and try again.");
  }
  const answer = await response.json().catch(() => null);
  // A success that is not JSON came from something other than the API, so it accepts nothing.
  if (!response.ok || answer === null) {
    throw new ApiFailure(response.status, answer?.message ?? "The server could not answer. Try again.");
  }
  return answer as T;
}

/** Sends the file straight to S3, because API payloads are size limited. Returns its key. */
export async function uploadDocument(
  api: <T>(path: string, body?: unknown) => Promise<T>,
  file: File,
): Promise<string> {
  const ticket = await api<UploadTicket>("/uploads", { filename: file.name, size: file.size });
  const form = new FormData();
  for (const [name, value] of Object.entries(ticket.fields)) form.append(name, value);
  // S3 ignores any field after the file.
  form.append("file", file);
  const refused = new ApiFailure(0, "The document could not be uploaded. Try again.");
  const response = await fetch(ticket.upload_url, { method: "POST", body: form }).catch(() => {
    throw refused;
  });
  if (!response.ok) throw refused;
  return ticket.document_key;
}
