import { ApiFailure } from "./api";

// DAILY_GENERATION_CAP in infra/lib/video-guide-stack.ts; a unit test keeps them equal.
export const DAILY_GENERATION_CAP = 5;

/** What a failed check of the access code means for the viewer. */
export function codeProblem(status: number): "wrong" | "unreachable" | "server" {
  if (status === 401) return "wrong";
  return status === 0 ? "unreachable" : "server";
}

export type UploadProblem =
  | { kind: "file"; message: string }
  | { kind: "upload-failed" }
  | { kind: "start-failed" }
  | { kind: "daily-limit" };

/** The state an upload or a start failure shows; a 401 shows none, because it returns to the code form. */
export function uploadProblem(stage: "upload" | "start", failure: ApiFailure): UploadProblem | null {
  if (failure.status === 401) return null;
  if (stage === "upload") {
    // The API's 400 names what is wrong with the file in words written for people.
    return failure.status === 400 ? { kind: "file", message: failure.message } : { kind: "upload-failed" };
  }
  // API Gateway throttling also answers 429, so only the daily cap's message tells them apart.
  if (failure.status === 429 && /daily limit/i.test(failure.message)) return { kind: "daily-limit" };
  return { kind: "start-failed" };
}
