import type { ReactNode } from "react";
import { interpolate } from "remotion";
import { settingOf } from "./catalog";
import { Face, LOOKS, Robot, Wonder, type Who } from "./figures";
import type { Character, Mood, Panel, Scene } from "./props";
import { StageView } from "./stage";
import { entered, FONT, SCENE_COLORS as C } from "./theme";

// Presentational, like the cards: every part draws from the frame it is given.
// A scene with a panel is the office desk: the bust at a laptop, beside the panel. Every other
// scene is staged in its setting by stage.tsx, with standing figures and the setting's props.
const MONO = "DejaVu Sans Mono, monospace";

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
// The companion stands to the protagonist's left, smaller, with its feet on the same desk line.
const COMPANION = "translate(-290 118) scale(0.85)";
// Panel timing, in frames from the scene's start.
const PANEL_AT = 4;
const TITLE_AT = 12;
const BODY_AT = 30;
const STAGGER = 22;
// On a long shot the panel's parts spread out until the last one starts by this share of it.
const SPREAD_UNTIL = 0.75;

/** Text that types in from `at`, one character every `perChar` frames. */
const Typed = ({ text, at, frame, perChar = 1 }: { text: string; at: number; frame: number; perChar?: number }) => {
  const shown = Math.floor(interpolate(frame - at, [0, text.length * perChar], [0, text.length], clamp));
  return <>{text.slice(0, shown)}</>;
};

/** A part that pops in at `at` with a spring. */
const Pop = ({ at, frame, fps, children }: { at: number; frame: number; fps: number; children: ReactNode }) => {
  const scale = entered(frame, at, fps, 10);
  return <div style={{ transform: `scale(${scale})`, transformOrigin: "left center", opacity: Math.min(1, scale) }}>{children}</div>;
};

const Icon = ({ state, size = 56 }: { state: "done" | "failed" | "pending" | "warning"; size?: number }) => {
  const back = { done: C.green, failed: C.red, pending: "none", warning: C.amber }[state];
  return (
    <svg width={size} height={size} viewBox="0 0 56 56" style={{ flex: `0 0 ${size}px` }}>
      <rect x="3" y="3" width="50" height="50" rx="12" fill={back} stroke={state === "pending" ? C.ink : back} strokeWidth="5" />
      {state === "done" && <path d="M15 29 L24 38 L41 18" stroke="white" strokeWidth="7" fill="none" strokeLinecap="round" />}
      {state === "failed" && <path d="M18 18 L38 38 M38 18 L18 38" stroke="white" strokeWidth="7" strokeLinecap="round" />}
      {state === "warning" && (
        <>
          <path d="M28 14 L28 32" stroke="white" strokeWidth="7" strokeLinecap="round" />
          <circle cx="28" cy="42" r="4" fill="white" />
        </>
      )}
    </svg>
  );
};

const Human = ({ who, mood, frame }: { who: Who; mood: Mood; frame: number }) => {
  const look = LOOKS[who];
  const breath = Math.sin(frame / 18) * 4;
  const tilt = mood === "puzzled" ? interpolate(frame, [10, 40], [0, -7], clamp) : 0;
  const bounce = mood === "happy" ? Math.abs(Math.sin(frame / 8)) * -6 : 0;
  const lean = mood === "focused" ? 8 : 0;
  const typing = mood === "focused";
  const leftHand = typing ? Math.abs(Math.sin(frame / 3)) * -10 : 0;
  const rightHand = typing ? Math.abs(Math.cos(frame / 3)) * -10 : 0;
  return (
    <g>
      {look.longHair && (
        <path d="M380 420 Q380 250 520 245 Q660 250 660 420 L670 600 L370 600 Z" fill={look.hair} transform={`translate(0 ${breath / 2})`} />
      )}
      <g transform={`translate(0 ${breath})`}>
        <path d="M380 790 L380 650 Q380 560 470 560 L570 560 Q660 560 660 650 L660 790 Z" fill={look.shirt} />
        <rect x="495" y="500" width="50" height="80" fill={look.skin} />
      </g>
      <g transform={`rotate(${tilt} 520 420) translate(0 ${breath / 2 + bounce + lean})`}>
        <Face who={who} mood={mood} frame={frame} />
      </g>
      {mood === "puzzled" && <Wonder frame={frame} />}
      {/* The laptop, seen from behind, and the hands on its keys. */}
      <rect x="395" y="650" width="250" height="160" rx="14" fill={C.laptop} />
      <circle cx="520" cy="728" r="14" fill={C.soft} opacity="0.7" />
      <ellipse cx="380" cy={790 + leftHand} rx="38" ry="22" fill={look.skin} />
      <ellipse cx="660" cy={790 + rightHand} rx="38" ry="22" fill={look.skin} />
    </g>
  );
};

/** One character in one mood. Tests find it by data-character and data-mood. */
export const CharacterView = ({ character, mood, frame }: { character: Character; mood: Mood; frame: number }) => (
  <g data-character={character} data-mood={mood}>
    {character === "robot" ? <Robot mood={mood} frame={frame} /> : <Human who={character} mood={mood} frame={frame} />}
  </g>
);

const Room = () => (
  <>
    <rect width="1920" height="1080" fill={C.wall} />
    {/* High on the wall, so the companion's head never overlaps it. */}
    <rect x="70" y="40" width="160" height="200" rx="12" fill={C.panel} opacity="0.6" />
    <circle cx="1780" cy="150" r="70" fill={C.soft} opacity="0.25" />
    <rect x="0" y="790" width="1920" height="290" fill={C.desk} />
    <rect x="0" y="790" width="1920" height="18" fill={C.deskEdge} />
  </>
);

type PanelProps = { panel: Panel; frame: number; fps: number; stagger: number };

const Title = ({ panel, frame, mono = false }: { panel: Panel; frame: number; mono?: boolean }) =>
  panel.title ? (
    <div style={{ fontSize: mono ? 30 : 42, fontWeight: 700, color: mono ? C.deskEdge : C.accent, fontFamily: mono ? MONO : FONT, marginBottom: 28 }}>
      <Typed text={panel.title} at={TITLE_AT} frame={frame} />
    </div>
  ) : null;

const CodeLines = ({ lines, at, frame, stagger, color = C.ink }: { lines: string[]; at: number; frame: number; stagger: number; color?: string }) => (
  <div style={{ fontFamily: MONO, fontSize: 34, lineHeight: 1.55, whiteSpace: "pre", color }}>
    {lines.map((line, index) => (
      <div key={index}>
        <Typed text={line} at={at + index * stagger} frame={frame} perChar={0.5} />
      </div>
    ))}
  </div>
);

const Tasks = ({ panel, frame, fps, stagger }: PanelProps) => (
  <>
    <Title panel={panel} frame={frame} />
    {panel.items.map((item, index) => (
      <Pop key={index} at={BODY_AT + index * stagger} frame={frame} fps={fps}>
        <div data-state={item.state} style={{ display: "flex", alignItems: "center", gap: 28, marginBottom: 26 }}>
          <Icon state={item.state} />
          <div style={{ fontSize: 42, fontWeight: 700, opacity: item.state === "done" ? 0.6 : 1 }}>{item.text}</div>
        </div>
      </Pop>
    ))}
  </>
);

const Code = ({ panel, frame, stagger }: PanelProps) => (
  <>
    <Title panel={panel} frame={frame} mono />
    <CodeLines lines={panel.lines} at={BODY_AT} frame={frame} stagger={stagger} />
  </>
);

const OUTCOMES = {
  success: { color: C.green, icon: "done" },
  failure: { color: C.red, icon: "failed" },
  warning: { color: C.amber, icon: "warning" },
} as const;

const Result = ({ panel, frame, fps, stagger }: PanelProps) => {
  const outcome = OUTCOMES[panel.outcome];
  return (
    <>
      <Pop at={TITLE_AT} frame={frame} fps={fps}>
        <div
          data-outcome={panel.outcome}
          style={{ display: "flex", alignItems: "center", gap: 28, background: outcome.color, color: "white", borderRadius: 40, padding: "26px 40px" }}
        >
          {/* The mark is white on a box of the badge's own color. */}
          <Icon state={outcome.icon} size={72} />
          <div style={{ fontSize: 54, fontWeight: 700 }}>{panel.title}</div>
        </div>
      </Pop>
      {panel.text && (
        <div style={{ fontSize: 42, lineHeight: 1.3, marginTop: 32 }}>
          <Typed text={panel.text} at={BODY_AT + stagger} frame={frame} />
        </div>
      )}
    </>
  );
};

const Message = ({ panel, frame, fps }: PanelProps) => (
  <Pop at={TITLE_AT} frame={frame} fps={fps}>
    <div style={{ fontSize: 36, fontWeight: 700, color: C.accent, marginBottom: 16 }}>{panel.title}</div>
    <div style={{ background: C.warnBack, borderRadius: "36px 36px 36px 8px", padding: "30px 40px", fontSize: 46, lineHeight: 1.3, minHeight: 60 }}>
      <Typed text={panel.text} at={BODY_AT} frame={frame} />
    </div>
  </Pop>
);

const Review = ({ panel, frame, fps, stagger }: PanelProps) => {
  const commentAt = BODY_AT + panel.lines.length * stagger;
  return (
    <>
      <CodeLines lines={panel.lines} at={TITLE_AT} frame={frame} stagger={stagger} color={C.green} />
      <div style={{ height: 28 }} />
      <Pop at={commentAt} frame={frame} fps={fps}>
        <div style={{ background: C.warnBack, border: `4px solid ${C.amber}`, borderRadius: 20, padding: "24px 32px", display: "flex", gap: 24 }}>
          <Icon state="warning" size={52} />
          <div>
            <div style={{ fontSize: 40, fontWeight: 700 }}>{panel.title}</div>
            {panel.text && (
              <div style={{ fontSize: 36, lineHeight: 1.3, marginTop: 8 }}>
                <Typed text={panel.text} at={commentAt + 10} frame={frame} />
              </div>
            )}
          </div>
        </div>
      </Pop>
    </>
  );
};

const PANELS = { tasks: Tasks, code: Code, result: Result, message: Message, review: Review };

/** How many parts of a panel start one after another, for spreading them across the shot. */
const STEPS: Record<Panel["kind"], (panel: Panel) => number> = {
  tasks: (panel) => panel.items.length - 1,
  code: (panel) => panel.lines.length - 1,
  result: () => 1,
  message: () => 0,
  review: (panel) => panel.lines.length,
};

/** The frames between parts: the fixed pace, or slower so a long shot keeps building until near its end. */
const staggerFor = (panel: Panel, frames?: number) => {
  const steps = STEPS[panel.kind](panel);
  if (!frames || steps < 1) return STAGGER;
  return Math.max(STAGGER, Math.floor((frames * SPREAD_UNTIL - BODY_AT) / steps));
};

/** The panel beside the characters: what the narration is about, in real, legible text. */
const PanelView = ({ panel, frame, fps, frames }: Omit<PanelProps, "stagger"> & { frames?: number }) => {
  const enter = entered(frame, PANEL_AT, fps, 16);
  const Body = PANELS[panel.kind];
  return (
    <div
      data-panel={panel.kind}
      style={{
        position: "absolute",
        left: 860,
        top: 170,
        width: 960,
        height: 600,
        boxSizing: "border-box",
        padding: "34px 48px",
        background: C.panel,
        border: `4px solid ${C.deskEdge}`,
        borderRadius: 28,
        overflow: "hidden",
        opacity: enter,
        transform: `translateX(${(1 - enter) * 140}px)`,
      }}
    >
      <div style={{ display: "flex", gap: 14, marginBottom: 26 }}>
        {[C.red, C.amber, C.green].map((color) => (
          <div key={color} style={{ width: 22, height: 22, borderRadius: "50%", background: color, opacity: 0.7 }} />
        ))}
      </div>
      <Body panel={panel} frame={frame} fps={fps} stagger={staggerFor(panel, frames)} />
    </div>
  );
};

/**
 * A full frame. A scene with a panel in the office (every scene recorded before settings existed)
 * is the desk room: the bust, an optional companion, and the panel. Any other is staged in its setting,
 * after the video's scenes before it (before, in order), so it never draws the same picture as the last.
 */
export const SceneView = ({ scene, before, frame, fps, frames }: { scene: Scene; before?: Scene[]; frame: number; fps: number; frames?: number }) => {
  const setting = settingOf(scene.setting);
  if (setting.id !== "office" || !scene.panel) return <StageView scene={scene} before={before} setting={setting} frame={frame} fps={fps} frames={frames} />;
  return (
    <div data-setting={setting.id} style={{ position: "relative", width: 1920, height: 1080, overflow: "hidden", fontFamily: FONT, color: C.ink }}>
      <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{ position: "absolute", left: 0, top: 0 }}>
        <Room />
        {scene.companion && (
          <g transform={COMPANION}>
            <CharacterView character={scene.companion} mood={scene.mood} frame={frame} />
          </g>
        )}
        <CharacterView character={scene.protagonist} mood={scene.mood} frame={frame} />
      </svg>
      <PanelView panel={scene.panel} frame={frame} fps={fps} frames={frames} />
    </div>
  );
};
