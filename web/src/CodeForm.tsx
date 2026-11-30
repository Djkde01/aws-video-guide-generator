import { type FormEvent, useRef, useState } from "react";
import { ApiFailure, apiRequest } from "./api";
import { Icon } from "./Icon";
import { Callout } from "./Notice";
import { codeProblem } from "./states";

export function CodeForm({ onAccepted, ended = false }: { onAccepted: (code: string) => void; ended?: boolean }) {
  const input = useRef<HTMLInputElement>(null);
  const [code, setCode] = useState("");
  const [problem, setProblem] = useState<ReturnType<typeof codeProblem> | null>(null);
  const [checking, setChecking] = useState(false);
  const [showEnded, setShowEnded] = useState(ended);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setChecking(true);
    setProblem(null);
    setShowEnded(false);
    try {
      await apiRequest(code, "/videos");
      onAccepted(code);
    } catch (failure) {
      setProblem(codeProblem(failure instanceof ApiFailure ? failure.status : 0));
      setChecking(false);
      // The button was disabled while checking, so focus returns to the code to correct it.
      input.current?.focus();
    }
  }

  return (
    <div className="centered">
      <form className="card access-form" onSubmit={submit}>
        {showEnded && (
          <Callout
            icon="lock"
            tone="warn"
            title="Your session ended because the access code changed. Enter the current code to continue."
          />
        )}
        <h2>Enter the access code</h2>
        <p className="muted">Ask the presenter for the code.</p>
        <label>
          Access code
          <input
            ref={input}
            type="password"
            autoComplete="off"
            required
            autoFocus={ended}
            value={code}
            aria-invalid={problem === "wrong"}
            aria-describedby={problem ? "code-error" : undefined}
            onChange={(event) => setCode(event.target.value)}
          />
        </label>
        {problem === "wrong" && (
          <div role="alert" id="code-error" className="field-error">
            <p className="field-error-title">
              <Icon name="circle-alert" />
              That code did not work.
            </p>
            <p className="muted">Check it and try again, or ask the presenter for the code.</p>
          </div>
        )}
        {problem === "unreachable" && (
          <div id="code-error">
            <Callout
              icon="wifi-off"
              title="Could not reach Video Guide."
              detail="Check the internet connection and press Enter again."
            />
          </div>
        )}
        {problem === "server" && (
          <div id="code-error">
            <Callout
              icon="circle-alert"
              title="Video Guide is not answering right now."
              detail="Wait a moment and press Enter again."
            />
          </div>
        )}
        <button className="primary wide" disabled={checking}>
          {checking ? (
            <>
              <Icon name="loader-circle" className="spin" />
              Checking
            </>
          ) : (
            <>
              Enter
              <Icon name="arrow-right" />
            </>
          )}
        </button>
      </form>
    </div>
  );
}
