import { type FormEvent, useState } from "react";
import { apiRequest } from "./api";
import { Icon } from "./Icon";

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
    <div className="centered">
      <form className="card access-form" onSubmit={submit}>
        <h2>Enter the access code</h2>
        <p className="muted">Ask the presenter for the code.</p>
        <label>
          Access code
          <input
            type="password"
            autoComplete="off"
            required
            value={code}
            aria-invalid={Boolean(error)}
            aria-describedby={error ? "code-error" : undefined}
            onChange={(event) => setCode(event.target.value)}
          />
        </label>
        {error && (
          <p role="alert" id="code-error" className="alert">
            <Icon name="circle-alert" />
            {error}
          </p>
        )}
        <button className="primary wide" disabled={checking}>
          Enter
          <Icon name="arrow-right" />
        </button>
      </form>
    </div>
  );
}
