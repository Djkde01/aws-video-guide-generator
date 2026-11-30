import { type ReactNode, useEffect, useRef } from "react";
import { Icon, type IconName } from "./Icon";

/** Moves focus to the first action once it appears, because the control that caused it may be gone. */
function useFocusFirstAction(enabled: boolean) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (enabled) box.current?.querySelector<HTMLElement>("a, button")?.focus();
  }, [enabled]);
  return box;
}

interface CalloutProps {
  icon: IconName;
  title: string;
  detail?: string;
  /** "warn" is for what may fix itself, such as a lost connection; "error" for what stopped. */
  tone?: "error" | "warn";
  focus?: boolean;
  children?: ReactNode;
}

/** A boxed message: icon and text say what happened, its actions what the viewer can do. */
export function Callout({ icon, title, detail, tone = "error", focus = false, children }: CalloutProps) {
  const box = useFocusFirstAction(focus);
  return (
    <div ref={box} role="alert" className={`callout callout-${tone}`}>
      <Icon name={icon} className="callout-icon" />
      <div className="callout-body">
        <p className="callout-title">{title}</p>
        {detail && <p className="muted">{detail}</p>}
        {children && <div className="callout-actions">{children}</div>}
      </div>
    </div>
  );
}

interface StateCardProps {
  icon: IconName;
  title: string;
  detail: string;
  /** The page's own heading level: h2 when the card stands for the page, h3 under a page title. */
  level?: 2 | 3;
  tone?: "error" | "neutral";
  children: ReactNode;
}

/** A centered card that takes the place of content that could not be shown. */
export function StateCard({ icon, title, detail, level = 2, tone = "neutral", children }: StateCardProps) {
  const Heading = level === 2 ? "h2" : "h3";
  return (
    <div role="alert" className={`card state-card state-card-${tone}`}>
      <Icon name={icon} className="state-card-icon" />
      <Heading className="state-card-title">{title}</Heading>
      <p className="muted">{detail}</p>
      {children}
    </div>
  );
}

export function TryAgain({ onClick, label = "Try again" }: { onClick: () => void; label?: string }) {
  return (
    <button type="button" className="secondary" onClick={onClick}>
      <Icon name="rotate-cw" />
      {label}
    </button>
  );
}
