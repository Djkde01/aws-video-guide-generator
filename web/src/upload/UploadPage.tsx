import { type FormEvent, useRef, useState } from "react";
import { uploadDocument } from "../api";
import { formatSize } from "../format";
import { Icon } from "../Icon";
import { useApi } from "../session";

const KINDS: Record<string, string> = { pdf: "PDF", txt: "Text", md: "Markdown" };

function kind(name: string): string {
  return KINDS[name.split(".").pop()?.toLowerCase() ?? ""] ?? "Document";
}

export function UploadPage() {
  const api = useApi();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [state, setState] = useState("");
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    setError("");
    try {
      setState("Uploading the document");
      const documentKey = await uploadDocument(api, file);
      setState("Starting the generation");
      const { generation_id } = await api<{ generation_id: string }>("/generations", {
        document_key: documentKey,
      });
      window.location.hash = `#/generations/${generation_id}`;
    } catch (failure) {
      setError((failure as Error).message);
      setState("");
    }
  }

  return (
    <form className="page upload-page" onSubmit={submit}>
      <h2>New videos</h2>
      <p className="lead">Upload one document. Video Guide writes 1 to 5 narrated videos in Spanish.</p>
      <div className="field">
        <label htmlFor="document">Document (PDF, TXT or MD)</label>
        {/* The native input stays focusable for keyboards; the box around it opens it on a click. */}
        <div className="picker" onClick={() => input.current?.click()}>
          <Icon name="file-text" className="picker-icon" />
          <div className="picker-info" id="document-info">
            <span className="picker-name">{file ? file.name : "No file chosen"}</span>
            {file && <span className="muted">{`${formatSize(file.size)} · ${kind(file.name)}`}</span>}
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
            aria-describedby="document-info"
            onClick={(event) => event.stopPropagation()}
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          />
        </div>
      </div>
      <div className="actions">
        <button className="primary" disabled={!file || Boolean(state)}>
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
      {error && (
        <p role="alert" className="alert">
          <Icon name="circle-alert" />
          {error}
        </p>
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
