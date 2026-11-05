import { type FormEvent, useState } from "react";
import { uploadDocument } from "../api";
import { useApi, useSession } from "../session";

export function UploadPage() {
  const { code } = useSession();
  const api = useApi();
  const [file, setFile] = useState<File | null>(null);
  const [state, setState] = useState("");
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    setError("");
    try {
      setState("Uploading the document");
      const documentKey = await uploadDocument(code, file);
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
    <form onSubmit={submit}>
      <h2>New videos</h2>
      <label>
        Document (PDF, TXT or MD)
        <input
          type="file"
          accept=".pdf,.txt,.md"
          required
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
        />
      </label>
      <button disabled={!file || Boolean(state)}>Generate videos</button>
      {state && <p role="status">{state}</p>}
      {error && <p role="alert">{error}</p>}
    </form>
  );
}
