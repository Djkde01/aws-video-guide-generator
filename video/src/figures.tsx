import { interpolate } from "remotion";
import type { Mood } from "./props";
import { COLORS, FONT, SCENE_COLORS as C } from "./theme";

// The people of the scenes. Face and Wonder draw in head coordinates (the head's center at 520 420,
// radius 100), shared by the bust at the office desk (scenes.tsx) and the standing Person below.
export const LOOKS = {
  female: { skin: "#c98f68", hair: "#3b2a1e", shirt: "#2f6f73", longHair: true },
  male: { skin: "#a8724e", hair: "#2a1d14", shirt: COLORS.highlight, longHair: false },
};
export type Who = keyof typeof LOOKS;

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
// Characters blink for BLINK_FRAMES every BLINK_EVERY frames.
const BLINK_EVERY = 96;
const BLINK_FRAMES = 4;
const wave = (frame: number, speed: number, size = 1) => Math.sin(frame / speed) * size;

/** The face, its hair and its expression for a mood. */
export const Face = ({ who, mood, frame }: { who: Who; mood: Mood; frame: number }) => {
  const look = LOOKS[who];
  const blink = frame % BLINK_EVERY < BLINK_FRAMES ? 0.1 : 1;
  const squint = { neutral: 1, puzzled: 1.1, focused: 0.65, happy: 0.8 }[mood];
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
    <>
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
    </>
  );
};

// The question mark's bubble and the dot that joins it to the head, in head coordinates, outlined
// STROKE wide, bobbing BOB up and down.
const WONDER = { bubble: { cx: 690, cy: 250, rx: 62, ry: 56 }, dot: { cx: 640, cy: 320, r: 12 }, stroke: 4, bob: 6 };

/** The question mark that floats beside a puzzled head. */
export const Wonder = ({ frame, flip = false }: { frame: number; flip?: boolean }) => (
  <g data-wonder opacity={interpolate(frame, [20, 32], [0, 1], clamp)} transform={`translate(0 ${Math.sin(frame / 10) * WONDER.bob})`}>
    <ellipse {...WONDER.bubble} fill={C.panel} stroke={C.deskEdge} strokeWidth={WONDER.stroke} />
    <circle {...WONDER.dot} fill={C.panel} stroke={C.deskEdge} strokeWidth={WONDER.stroke} />
    <text x={WONDER.bubble.cx} y="280" transform={flip ? "translate(1380 0) scale(-1 1)" : undefined} fontSize="80" textAnchor="middle" fill={C.accent} fontFamily={FONT} fontWeight="700">
      ?
    </text>
  </g>
);

// What a person wears in a setting: the setting decides, never the model.
export type Outfit = { top?: string; pants: string; coat?: string; vest?: boolean; hat?: boolean; stethoscope?: boolean };
const OUTFITS = new Map<string, Outfit>([
  ["office", { pants: "#4a5a6a" }],
  ["lab", { pants: "#4a5a6a", coat: C.panel }],
  ["clinic", { top: "#4f9a94", pants: "#4f9a94", stethoscope: true }],
  ["classroom", { pants: C.laptop, coat: "#7a8f5a" }],
  ["site", { top: "#6f8fae", pants: "#3f5a7a", vest: true, hat: true }],
  ["generic", { top: "#8a6a9e", pants: C.laptop }],
]);
export const outfitOf = (setting: string) => OUTFITS.get(setting) ?? OUTFITS.get("generic")!;

// A pose sets each arm as [upper arm, forearm] angles in degrees (0 hangs down, 90 points to the
// right of the frame, where the props stand), and a forearm length share for arms held toward the camera.
export const POSES = ["present", "point", "think", "hold", "walk", "cheer"] as const;
export type Pose = (typeof POSES)[number];
type Arm = [number, number, number?];
const ARMS: Record<Pose, (frame: number) => [Arm, Arm]> = {
  present: (frame) => [[-12, -8], [50, 85 + wave(frame, 20, 6)]],
  point: (frame) => [[-10, -6], [92 + wave(frame, 15, 4), 96 + wave(frame, 15, 4)]],
  think: () => [[25, 170], [10, 6]],
  hold: () => [[0, 100, 0.55], [0, -100, 0.55]],
  walk: (frame) => [[-wave(frame, 7, 20), 8 - wave(frame, 7, 20)], [wave(frame, 7, 20), 8 + wave(frame, 7, 20)]],
  cheer: (frame) => [[-155 + wave(frame, 8, 8), -168], [155 - wave(frame, 8, 8), 168]],
};
const SHOULDER = [-84, -440];
const UPPER = 120;
const FORE = 105;

const SLEEVE = 36;
const HAND = 21;

/** Where an arm's shoulder, elbow and hand are, in the body's coordinates. */
const jointsOf = (side: -1 | 1, arm: Arm) => {
  const [upper, fore, share = 1] = arm;
  const rad = (deg: number) => (deg * Math.PI) / 180;
  const sx = SHOULDER[0] * -side;
  const ex = sx + Math.sin(rad(upper)) * UPPER;
  const ey = SHOULDER[1] + Math.cos(rad(upper)) * UPPER;
  return { sx, ex, ey, hx: ex + Math.sin(rad(fore)) * FORE * share, hy: ey + Math.cos(rad(fore)) * FORE * share };
};

// The body without its arms, around the feet at 0 0: the coat's width, and the hair's top with a bounce.
const BODY = { half: 110, top: -660 };
// One cycle of the arms' slowest wave, sampled, so a reach holds at every frame of a shot.
const SWAY = Array.from({ length: 24 }, (_, n) => n * 4);
const REACH = new Map<string, { left: number; right: number; top: number }>();

/**
 * Where a puzzled person's question bubble and its dot reach, in the body's coordinates, at any tilt of
 * the head, bob of the bubble, breath and bounce: points along their outlines, through the head's place.
 */
const wonderPoints = (pose: Pose) => {
  const { bubble, dot, stroke, bob } = WONDER;
  const outline = [
    [bubble.cx, bubble.cy, bubble.rx + stroke / 2, bubble.ry + stroke / 2],
    [dot.cx, dot.cy, dot.r + stroke / 2, dot.r + stroke / 2],
  ].flatMap(([cx, cy, rx, ry]) => Array.from({ length: 72 }, (_, n) => (n * Math.PI) / 36).map((a) => [cx + rx * Math.cos(a), cy + ry * Math.sin(a)]));
  const lift = BREATH + (pose === "cheer" ? BOUNCE : 0);
  return Array.from({ length: TILT + 1 }, (_, k) => (-k * Math.PI) / 180).flatMap((turn) =>
    outline.flatMap(([x, y]) =>
      [-bob, bob].flatMap((shift) => {
        const [dx, dy] = [x - HEAD_AT.cx, y + shift - HEAD_AT.cy];
        const [tx, ty] = [dx * Math.cos(turn) - dy * Math.sin(turn), dx * Math.sin(turn) + dy * Math.cos(turn)];
        const [bx, by] = [HEAD_AT.x + tx * HEAD_AT.scale, HEAD_AT.y + ty * HEAD_AT.scale];
        return [[bx, by - lift, 0], [bx, by + BREATH, 0]];
      }),
    ),
  );
};

/**
 * How far a person facing right reaches in a pose, at any frame: the box of its body and both arms,
 * hands and sleeves included, and a puzzled person's question bubble, relative to its feet. The stage
 * keeps this box clear of what it must not hide.
 */
export const reachOf = (pose: Pose, mood?: Mood) => {
  const key = `${pose}${mood === "puzzled" ? ":puzzled" : ""}`;
  const known = REACH.get(key);
  if (known) return known;
  const points = SWAY.flatMap((frame) => {
    const [left, right] = ARMS[pose](frame);
    return ([[-1, left], [1, right]] as const).flatMap(([side, arm]) => {
      const { ex, ey, hx, hy } = jointsOf(side, arm);
      return [[ex, ey, SLEEVE / 2], [hx, hy, HAND]];
    });
  }).concat(mood === "puzzled" ? wonderPoints(pose) : []);
  const reach = {
    left: Math.min(-BODY.half, ...points.map(([x, , pad]) => x - pad)),
    right: Math.max(BODY.half, ...points.map(([x, , pad]) => x + pad)),
    top: Math.min(BODY.top, ...points.map(([, y, pad]) => y - pad)),
  };
  REACH.set(key, reach);
  return reach;
};

const ArmView = ({ side, arm, sleeve, skin }: { side: -1 | 1; arm: Arm; sleeve: string; skin: string }) => {
  const { sx, ex, ey, hx, hy } = jointsOf(side, arm);
  return (
    <>
      <path d={`M${sx} ${SHOULDER[1]} L${ex} ${ey} L${hx} ${hy}`} stroke={sleeve} strokeWidth={SLEEVE} fill="none" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx={hx} cy={hy} r={HAND} fill={skin} />
    </>
  );
};

// The head sits on the body at this place and size, in the body's coordinates (feet at 0 0); its
// center is at 520 420 in head coordinates. A puzzled head tilts up to TILT degrees, and the body
// breathes BREATH up and down.
const HEAD_AT = { x: 0, y: -545, scale: 0.78, cx: 520, cy: 420 };
const HEAD = `translate(${HEAD_AT.x} ${HEAD_AT.y}) scale(${HEAD_AT.scale}) translate(${-HEAD_AT.cx} ${-HEAD_AT.cy})`;
const TILT = 7;
const BREATH = 3;
const BOUNCE = 10;

/**
 * A standing person, feet at 0 0 and about 640 tall, dressed for the setting, in a pose and a mood,
 * facing right (1) or turned to the left (-1), its question mark still reading the right way.
 * Tests find it by data-character, data-mood and data-pose.
 */
type PersonProps = { who: Who; mood: Mood; pose: Pose; outfit: Outfit; frame: number; facing?: 1 | -1 };
export const Person = ({ who, mood, pose, outfit, frame, facing = 1 }: PersonProps) => {
  const look = LOOKS[who];
  const top = outfit.top ?? look.shirt;
  const breath = wave(frame, 18, BREATH);
  const bounce = pose === "cheer" || mood === "happy" ? -Math.abs(Math.sin(frame / 8)) * BOUNCE : 0;
  const stride = pose === "walk" ? wave(frame, 7, 16) : 0;
  const tilt = mood === "puzzled" ? interpolate(frame, [10, 40], [0, -TILT], clamp) : 0;
  const [left, right] = ARMS[pose](frame);
  const sleeve = outfit.coat ?? top;
  return (
    <g data-character={who} data-mood={mood} data-pose={pose} transform={`translate(0 ${bounce})${facing < 0 ? " scale(-1 1)" : ""}`}>
      {[-1, 1].map((side) => (
        <g key={side} transform={`rotate(${side * stride} ${side * 34} -230)`}>
          <rect x={side * 34 - 26} y="-236" width="52" height="226" rx="20" fill={outfit.pants} />
          <ellipse cx={side * 40} cy="-10" rx="38" ry="16" fill={C.laptop} />
        </g>
      ))}
      {look.longHair && (
        <g transform={HEAD}>
          <path d="M380 420 Q380 250 520 245 Q660 250 660 420 L670 600 L370 600 Z" fill={look.hair} />
        </g>
      )}
      <g transform={`translate(0 ${breath})`}>
        <path d="M-92 -432 Q-92 -462 -60 -462 L60 -462 Q92 -462 92 -432 L86 -220 L-86 -220 Z" fill={top} />
        {outfit.coat && <path d="M-96 -436 Q-96 -462 -58 -462 L-14 -462 L-6 -150 L-104 -150 Z M96 -436 Q96 -462 58 -462 L14 -462 L6 -150 L104 -150 Z" fill={outfit.coat} />}
        {outfit.vest && (
          <>
            <path d="M-88 -440 L-26 -460 L-20 -226 L-84 -226 Z M88 -440 L26 -460 L20 -226 L84 -226 Z" fill={C.amber} />
            <path d="M-86 -300 L-22 -300 M22 -300 L86 -300" stroke={C.panel} strokeWidth="12" />
          </>
        )}
        <rect x="-18" y="-492" width="36" height="40" fill={look.skin} />
        {outfit.stethoscope && <path d="M-40 -462 Q-44 -360 0 -350 Q44 -360 40 -462" stroke={C.ink} strokeWidth="7" fill="none" />}
        {pose === "hold" && (
          <g>
            <rect x="-72" y="-420" width="144" height="120" rx="10" fill={C.deskEdge} />
            <rect x="-60" y="-408" width="120" height="98" rx="6" fill={C.panel} />
            <rect x="-24" y="-428" width="48" height="18" rx="6" fill={C.steelDark} />
          </g>
        )}
        <ArmView side={-1} arm={left} sleeve={sleeve} skin={look.skin} />
        <ArmView side={1} arm={right} sleeve={sleeve} skin={look.skin} />
        <g transform={`${HEAD} rotate(${tilt} ${HEAD_AT.cx} ${HEAD_AT.cy})`}>
          <Face who={who} mood={mood} frame={frame} />
          {outfit.hat && (
            <>
              <path d="M412 372 Q418 268 520 264 Q622 268 628 372 Z" fill={C.amber} />
              <rect x="392" y="360" width="256" height="22" rx="11" fill={C.amber} />
            </>
          )}
          {mood === "puzzled" && <Wonder frame={frame} flip={facing < 0} />}
        </g>
      </g>
    </g>
  );
};

const ROBOT = { shell: "#8fb3b0", face: C.panel, eyes: C.ink };

/** The robot companion, in head coordinates like the bust: it hovers over the line at y 788. */
export const Robot = ({ mood, frame }: { mood: Mood; frame: number }) => {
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
