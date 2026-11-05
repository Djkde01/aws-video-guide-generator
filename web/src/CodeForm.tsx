import { type FormEvent, useState } from "react";
import { apiRequest } from "./api";

export function CodeForm({ onAccepted }: { onAccepted: (code: string) => void }) {
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [checking, setChecking] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setChecking(true);
    setError("");
    try {
      await apiRequest(code, "/videos");
      onAccepted(code);
    } catch (failure) {
      setError((failure as Error).message);
      setChecking(false);
    }
  }

  return (
    <form onSubmit={submit}>
      <label>
        Access code
        <input
          type="password"
          autoComplete="off"
          required
          value={code}
          onChange={(event) => setCode(event.target.value)}
        />
      </label>
      <button disabled={checking}>Enter</button>
      {error && <p role="alert">{error}</p>}
    </form>
  );
}
