import { formatSize } from "../format";

// The API's limit, MAX_DOCUMENT_BYTES in pipeline/src/video_guide/config.py; a unit test keeps them equal.
export const MAX_DOCUMENT_BYTES = 25 * 1024 * 1024;

const SUPPORTED = /\.(pdf|txt|md)$/i;

/** Why the API would refuse this file, checked before any request; "" when it is fine. */
export function fileProblem(file: { name: string; size: number }): string {
  if (!SUPPORTED.test(file.name)) return "This file type is not supported. Choose a PDF, TXT or MD file.";
  if (file.size === 0) return "This file is empty. Choose a file with text in it.";
  if (file.size > MAX_DOCUMENT_BYTES) {
    return `This file is ${formatSize(file.size)}. The limit is ${MAX_DOCUMENT_BYTES / (1024 * 1024)} MB. Choose a smaller file.`;
  }
  return "";
}
