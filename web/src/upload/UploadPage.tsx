import { type FormEvent, useRef, useState } from "react";
import { ApiFailure, uploadDocument } from "../api";
import { formatSize } from "../format";
import { Icon } from "../Icon";
import { Callout, TryAgain } from "../Notice";
import { useApi } from "../session";
import { DAILY_GENERATION_CAP, type UploadProblem, uploadProblem } from "../states";
import { fileProblem } from "./file-check";

const KINDS: Record<string, string> = { pdf: "PDF", txt: "Text", md: "Markdown" };

function kind(name: string): string | undefined {
  return KINDS[name.split(".").pop()?.toLowerCase() ?? ""];
}

function failureOf(error: unknown): ApiFailure {
  return error instanceof ApiFailure ? error : new ApiFailure(0, "");
}

export function UploadPage() {
  const api = useApi();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  // Kept after an upload, so that a failed start tries again without uploading twice.
  const [documentKey, setDocumentKey] = useState("");
  const [state, setState] = useState("");
  const [problem, setProblem] = useState<UploadProblem | null>(null);
  const invalid = file ? fileProblem(file) : "";
  const fileError = invalid || (problem?.kind === "file" ? problem.message : "");

  function choose(next: File | null) {
    setFile(next);
    setDocumentKey("");
    setProblem(null);
  }

  async function start(key: string) {
    setState("Starting the generation");
    try {
      const { generation_id } = await api<{ generation_id: string }>("/generations", { document_key: key });
      window.location.hash = `#/generations/${generation_id}`;
    } catch (failure) {
      setProblem(uploadProblem("start", failureOf(failure)));
      setState("");
    }
  }

  async function upload() {
    if (!file || invalid) return;
    setProblem(null);
    if (documentKey) return start(documentKey);
    setState("Uploading the document");
    let key: string;
    try {
      key = await uploadDocument(api, file);
    } catch (failure) {
      setProblem(uploadProblem("upload", failureOf(failure)));
      setState("");
      return;
    }
    setDocumentKey(key);
    await start(key);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void upload();
  }

  const meta = file ? [formatSize(file.size), kind(file.name)].filter(Boolean).join(" · ") : "";
  return (
    <form className="page upload-page" onSubmit={submit}>
      <h2>New videos</h2>
      <p className="lead">Upload one document. Video Guide writes 1 to 5 narrated videos in Spanish.</p>
      <div className="field">
        <label htmlFor="document">Document (PDF, TXT or MD)</label>
        {/* The native input stays focusable for keyboards; the box around it opens it on a click. */}
        <div className={fileError ? "picker invalid" : "picker"} onClick={() => input.current?.click()}>
          <Icon name={fileError ? "file-x" : "file-text"} className="picker-icon" />
          <div className="picker-info" id="document-info">
            <span className="picker-name">{file ? file.name : "No file chosen"}</span>
            {file && <span className="muted">{meta}</span>}
          </div>
          <span className="secondary" aria-hidden="true">
            {file ? "Choose another file" : "Choose a file"}
          </span>
          <input
            ref={input}
            id="document"
            className="visually-hidden"
            type="file"
            accept=".pdf,.txt,.md"
            required
            aria-invalid={Boolean(fileError)}
            aria-describedby={fileError ? "document-info document-error" : "document-info"}
            onClick={(event) => event.stopPropagation()}
            onChange={(event) => choose(event.target.files?.[0] ?? null)}
          />
        </div>
        {fileError && (
          <p role="alert" id="document-error" className="field-error-title">
            <Icon name="circle-alert" />
            {fileError}
          </p>
        )}
      </div>
      <div className="actions">
        <button
          className="primary"
          disabled={!file || Boolean(fileError) || Boolean(state) || problem?.kind === "daily-limit"}
        >
          <Icon name="sparkles" />
          Generate videos
        </button>
        {state && (
          <p className="status-line">
            <Icon name="loader-circle" className="spin" />
            <span role="status">{state}</span>
          </p>
        )}
      </div>
      {problem?.kind === "upload-failed" && (
        <Callout
          icon="circle-alert"
          title="The document could not be uploaded."
          detail="Check the connection and try again. Your file is still selected."
          focus
        >
          <TryAgain onClick={() => void upload()} />
        </Callout>
      )}
      {problem?.kind === "start-failed" && (
        <Callout icon="circle-alert" title="The generation could not start." detail="Your document was uploaded. Try again." focus>
          <TryAgain onClick={() => void upload()} />
        </Callout>
      )}
      {problem?.kind === "daily-limit" && (
        <Callout
          icon="timer-off"
          title={`Today's limit of ${DAILY_GENERATION_CAP} generations was reached.`}
          detail="Try again tomorrow, or watch the videos already made."
          focus
        >
          <a className="text-link" href="#/">
            Go to your videos
            <Icon name="arrow-right" />
          </a>
        </Callout>
      )}
      <p className="sequence">
        <span className="muted">Status, in order:</span>
        <strong>1 Uploading the document</strong>
        <Icon name="arrow-right" className="muted" />
        <strong>2 Starting the generation</strong>
      </p>
    </form>
  );
}
