import type { ReactNode } from "react";
import { interpolate } from "remotion";
import { BackdropView } from "./backdrops";
import { propsOf, settingOf } from "./catalog";
import { PropLabels, PropsView } from "./drawings";
import type { Character, Mood, Panel, Scene } from "./props";
import { COLORS, entered, FONT, SCENE_COLORS as C } from "./theme";

// Presentational, like the cards: every part draws from the frame it is given.
// One fixed cast in one setting of the catalog, so a character looks the same in every scene.
const MONO = "DejaVu Sans Mono, monospace";
const LOOKS = {
  female: { skin: "#c98f68", hair: "#3b2a1e", shirt: "#2f6f73", longHair: true },
  male: { skin: "#a8724e", hair: "#2a1d14", shirt: COLORS.highlight, longHair: false },
};
const ROBOT = { shell: "#8fb3b0", face: C.panel, eyes: C.ink };

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
// Characters blink for BLINK_FRAMES every BLINK_EVERY frames.
const BLINK_EVERY = 96;
const BLINK_FRAMES = 4;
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

const Human = ({ who, mood, frame, laptop }: { who: "female" | "male"; mood: Mood; frame: number; laptop: boolean }) => {
  const look = LOOKS[who];
  const breath = Math.sin(frame / 18) * 4;
  const blink = frame % BLINK_EVERY < BLINK_FRAMES ? 0.1 : 1;
  const tilt = mood === "puzzled" ? interpolate(frame, [10, 40], [0, -7], clamp) : 0;
  const bounce = mood === "happy" ? Math.abs(Math.sin(frame / 8)) * -6 : 0;
  const lean = mood === "focused" ? 8 : 0;
  const squint = { neutral: 1, puzzled: 1.1, focused: 0.65, happy: 0.8 }[mood];
  const typing = mood === "focused";
  const leftHand = typing ? Math.abs(Math.sin(frame / 3)) * -10 : 0;
  const rightHand = typing ? Math.abs(Math.cos(frame / 3)) * -10 : 0;
  const brows = {
    neutral: ["M468 398 L500 396", "M545 396 L577 398"],
    puzzled: ["M468 384 L500 376", "M545 398 L577 402"],
    focused: ["M468 398 L500 406", "M545 406 L577 398"],
    happy: ["M468 394 Q484 384 500 392", "M545 392 Q561 384 577 394"],
  }[mood];
  const mouth = {
    neutral: <path d="M500 474 Q522 486 544 474" stroke={C.ink} strokeWidth="6" fill="none" strokeLinecap="round" />,
    puzzled: <path d="M500 480 Q512 472 524 480 Q536 488 546 478" stroke={C.ink} strokeWidth="6" fill="none" strokeLinecap="round" />,
    focused: <path d="M506 478 L538 478" stroke={C.ink} strokeWidth="6" strokeLinecap="round" />,
    happy: <path d="M492 468 Q522 508 552 468 Z" fill={C.ink} />,
  }[mood];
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
        <circle cx="520" cy="420" r="100" fill={look.skin} />
        {look.longHair ? (
          <path d="M420 400 Q430 300 520 300 Q615 300 622 395 Q560 330 470 360 Z" fill={look.hair} />
        ) : (
          <path d="M418 410 Q412 310 520 302 Q628 310 622 410 Q610 350 560 345 Q500 362 450 350 Q428 365 418 410 Z" fill={look.hair} />
        )}
        <ellipse data-eye="left" cx="485" cy="430" rx="9" ry={13 * blink * squint} fill={C.ink} />
        <ellipse data-eye="right" cx="560" cy="430" rx="9" ry={13 * blink * squint} fill={C.ink} />
        {brows.map((d) => (
          <path key={d} d={d} stroke={look.hair} strokeWidth="7" fill="none" strokeLinecap="round" />
        ))}
        {mood === "happy" && (
          <>
            <circle cx="462" cy="462" r="14" fill={C.red} opacity="0.18" />
            <circle cx="582" cy="462" r="14" fill={C.red} opacity="0.18" />
          </>
        )}
        {mouth}
      </g>
      {mood === "puzzled" && (
        <g opacity={interpolate(frame, [20, 32], [0, 1], clamp)} transform={`translate(0 ${Math.sin(frame / 10) * 6})`}>
          <ellipse cx="690" cy="250" rx="62" ry="56" fill={C.panel} stroke={C.deskEdge} strokeWidth="4" />
          <circle cx="640" cy="320" r="12" fill={C.panel} stroke={C.deskEdge} strokeWidth="4" />
          <text x="690" y="280" fontSize="80" textAnchor="middle" fill={C.accent} fontFamily={FONT} fontWeight="700">
            ?
          </text>
        </g>
      )}
      {/* The laptop, seen from behind, on the office desk, and the hands on its keys or the surface. */}
      {laptop && (
        <>
          <rect x="395" y="650" width="250" height="160" rx="14" fill={C.laptop} />
          <circle cx="520" cy="728" r="14" fill={C.soft} opacity="0.7" />
        </>
      )}
      <ellipse cx="380" cy={790 + leftHand} rx="38" ry="22" fill={look.skin} />
      <ellipse cx="660" cy={790 + rightHand} rx="38" ry="22" fill={look.skin} />
    </g>
  );
};

const Robot = ({ mood, frame }: { mood: Mood; frame: number }) => {
  const hover = Math.sin(frame / 12) * 8;
  const light = { neutral: C.soft, puzzled: C.amber, focused: C.accent, happy: C.green }[mood];
  const pulse = 0.6 + 0.4 * Math.abs(Math.sin(frame / 10));
  const eyes = {
    neutral: (
      <>
        <circle cx="480" cy="420" r="16" fill={ROBOT.eyes} />
        <circle cx="560" cy="420" r="16" fill={ROBOT.eyes} />
      </>
    ),
    puzzled: (
      <>
        <circle cx="480" cy="420" r="20" fill={ROBOT.eyes} />
        <circle cx="560" cy="424" r="9" fill={ROBOT.eyes} />
      </>
    ),
    focused: (
      <>
        <rect x="462" y="414" width="36" height="12" rx="6" fill={ROBOT.eyes} />
        <rect x="542" y="414" width="36" height="12" rx="6" fill={ROBOT.eyes} />
      </>
    ),
    happy: (
      <>
        <path d="M462 428 Q480 400 498 428" stroke={ROBOT.eyes} strokeWidth="9" fill="none" strokeLinecap="round" />
        <path d="M542 428 Q560 400 578 428" stroke={ROBOT.eyes} strokeWidth="9" fill="none" strokeLinecap="round" />
      </>
    ),
  }[mood];
  // A scan line sweeps the face while the robot works.
  const scan = mood === "focused" ? 370 + ((frame * 3) % 110) : null;
  return (
    <g>
      <ellipse cx="520" cy="788" rx={90 - hover} ry="12" fill={C.deskEdge} opacity="0.35" />
      <g transform={`translate(0 ${hover})`}>
        <line x1="520" y1="330" x2="520" y2="290" stroke={ROBOT.shell} strokeWidth="10" />
        <circle cx="520" cy="280" r="16" fill={light} opacity={pulse} />
        <rect x="410" y="330" width="220" height="180" rx="44" fill={ROBOT.shell} />
        <rect x="436" y="356" width="168" height="128" rx="30" fill={ROBOT.face} />
        {eyes}
        {mood !== "focused" && (
          <path
            d={mood === "happy" ? "M494 456 Q520 476 546 456" : mood === "puzzled" ? "M500 462 L540 456" : "M500 460 L540 460"}
            stroke={ROBOT.eyes}
            strokeWidth="6"
            fill="none"
            strokeLinecap="round"
          />
        )}
        {scan !== null && <rect x="440" y={scan} width="160" height="8" fill={C.soft} opacity="0.5" />}
        <rect x="440" y="530" width="160" height="170" rx="36" fill={ROBOT.shell} />
        <circle cx="520" cy="600" r="22" fill={light} opacity={pulse} />
        <rect x="392" y={mood === "happy" ? 520 : 550} width="34" height="110" rx="17" fill={ROBOT.shell} transform={mood === "happy" ? "rotate(-30 409 550)" : undefined} />
        <rect x="614" y="550" width="34" height="110" rx="17" fill={ROBOT.shell} />
      </g>
    </g>
  );
};

/** One character in one mood. Tests find it by data-character and data-mood. A human has a laptop at the office. */
export const CharacterView = ({ character, mood, frame, laptop = true }: { character: Character; mood: Mood; frame: number; laptop?: boolean }) => (
  <g data-character={character} data-mood={mood}>
    {character === "robot" ? <Robot mood={mood} frame={frame} /> : <Human who={character} mood={mood} frame={frame} laptop={laptop} />}
  </g>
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
 * A full frame: the setting's backdrop, the protagonist, an optional companion, and beside them
 * either the panel, which only the office draws, or the props the scene names from its setting.
 */
export const SceneView = ({ scene, frame, fps, frames }: { scene: Scene; frame: number; fps: number; frames?: number }) => {
  const setting = settingOf(scene.setting);
  const office = setting.id === "office";
  const panel = office ? scene.panel : null;
  const placed = panel ? [] : propsOf(setting, scene.props);
  return (
    <div data-setting={setting.id} style={{ position: "relative", width: 1920, height: 1080, overflow: "hidden", fontFamily: FONT, color: C.ink }}>
      <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{ position: "absolute", left: 0, top: 0 }}>
        <BackdropView setting={setting.id} frame={frame} />
        {scene.companion && (
          <g transform={COMPANION}>
            <CharacterView character={scene.companion} mood={scene.mood} frame={frame} laptop={office} />
          </g>
        )}
        <CharacterView character={scene.protagonist} mood={scene.mood} frame={frame} laptop={office} />
        <PropsView props={placed} frame={frame} fps={fps} />
      </svg>
      {panel ? <PanelView panel={panel} frame={frame} fps={fps} frames={frames} /> : <PropLabels props={placed} frame={frame} fps={fps} />}
    </div>
  );
};
