import type { ReactNode } from "react";
import { SCENE_COLORS as C } from "./theme";

// How each setting of the catalog (settings.json) is staged: a back layer (wall or sky, floor, what
// hangs on the wall), a middle layer (furniture), where the figure stands, and the places for props.
// Each setting has, for each placement its props use, as many places as it has such props, up to a
// full scene plus one coming in (4), so a prop that comes in never needs the place of one that stays.
// The furniture stands right of the figure's home and leaves it room to move; no two places, nor a
// place and the furniture, meet even while a prop comes in or leaves (tests/scenes.test.tsx). The component decides all of it; the model only names the setting and props.
// Layers move at different speeds under the camera, so each prop sits in the layer of what holds it.
// holds lists the placements of the catalog (floor, surface, wall) a slot can take, by what the
// backdrop draws under it. surfaces are the boxes of the furniture that holds props (desk, bench,
// cart, table, shelf), which the figure never stands in front of.
export type Layer = "back" | "mid" | "front";
export type Slot = { x: number; y: number; scale: number; layer: Layer; holds: string[] };
export type Box = { x: number; y: number; width: number; height: number };
type Part = (props: { frame: number }) => ReactNode;
export type Layout = { figure: { x: number; y: number }; slots: Slot[]; surfaces: Box[]; Back: Part; Mid: Part };

// Wider than the frame, so the camera's pan and zoom never show an edge.
const WIDE = { x: -160, width: 2240 };
const HORIZON = 640;

const Room = ({ wall, floor }: { wall: string; floor: string }) => (
  <>
    <rect x={WIDE.x} y="-40" width={WIDE.width} height={HORIZON + 40} fill={wall} />
    <path d={`M${WIDE.x} ${HORIZON} L2080 ${HORIZON} L2080 1120 L${WIDE.x} 1120 Z`} fill={floor} />
    <path d={`M${WIDE.x} ${HORIZON} L2080 ${HORIZON}`} stroke={C.ink} strokeWidth="4" opacity="0.15" />
  </>
);
const Window = ({ x, y }: { x: number; y: number }) => (
  <>
    <rect x={x} y={y} width="260" height="220" rx="10" fill={C.sky} stroke={C.panel} strokeWidth="12" />
    <path d={`M${x + 130} ${y} L${x + 130} ${y + 220} M${x} ${y + 110} L${x + 260} ${y + 110}`} stroke={C.panel} strokeWidth="10" />
  </>
);

const office: Layout = {
  figure: { x: 540, y: 1000 },
  surfaces: [{ x: 960, y: 720, width: 580, height: 244 }],
  slots: [
    { x: 1060, y: 720, scale: 0.66, layer: "mid", holds: ["surface"] },
    { x: 1250, y: 720, scale: 0.66, layer: "mid", holds: ["surface"] },
    { x: 1440, y: 720, scale: 0.66, layer: "mid", holds: ["surface"] },
    { x: 1700, y: 1050, scale: 0.8, layer: "front", holds: ["floor"] },
    { x: 1760, y: 700, scale: 0.5, layer: "back", holds: ["floor"] },
  ],
  Back: () => (
    <>
      <Room wall={C.wall} floor="#dcb98f" />
      <rect x="70" y="40" width="160" height="200" rx="12" fill={C.panel} opacity="0.6" />
      <Window x={1240} y={90} />
      <circle cx="1800" cy="150" r="60" fill={C.soft} opacity="0.25" />
    </>
  ),
  Mid: () => (
    <g data-surface="desk">
      <rect x="980" y="744" width="540" height="140" fill={C.deskEdge} />
      <rect x="990" y="884" width="26" height="80" fill={C.laptop} />
      <rect x="1484" y="884" width="26" height="80" fill={C.laptop} />
      <rect x="960" y="720" width="580" height="26" rx="8" fill={C.desk} />
    </g>
  ),
};

const lab: Layout = {
  figure: { x: 520, y: 1000 },
  surfaces: [{ x: 970, y: 720, width: 680, height: 240 }],
  slots: [
    { x: 1057, y: 720, scale: 0.58, layer: "mid", holds: ["surface"] },
    { x: 1227, y: 720, scale: 0.58, layer: "mid", holds: ["surface"] },
    { x: 1397, y: 720, scale: 0.58, layer: "mid", holds: ["surface"] },
    { x: 1567, y: 720, scale: 0.58, layer: "mid", holds: ["surface"] },
    // The tank stands on the floor behind the bench's end, near the wall.
    { x: 1750, y: 700, scale: 0.5, layer: "back", holds: ["floor"] },
  ],
  Back: () => (
    <>
      <Room wall="#e4ebe3" floor="#c3cccb" />
      {[0, 1, 2].map((row) => (
        <line key={row} x1={WIDE.x} y1={160 + row * 160} x2="2080" y2={160 + row * 160} stroke={C.panel} strokeWidth="6" />
      ))}
      <rect x="1100" y="250" width="640" height="16" rx="6" fill={C.steelDark} />
      {[0, 1, 2, 3, 4].map((n) => (
        <rect key={n} x={1140 + n * 120} y={170 - (n % 2) * 30} width="56" height={80 + (n % 2) * 30} rx="14" fill={[C.water, C.leaf, C.soft][n % 3]} opacity="0.6" />
      ))}
    </>
  ),
  Mid: () => (
    <g data-surface="bench">
      <rect x="990" y="744" width="640" height="216" fill={C.steelDark} />
      {[0, 1, 2, 3].map((n) => (
        <rect key={n} x={1004 + n * 156} y="770" width="144" height="80" rx="6" fill={C.steel} />
      ))}
      <rect x="970" y="720" width="680" height="26" rx="6" fill={C.steel} />
    </g>
  ),
};

const clinic: Layout = {
  figure: { x: 520, y: 1000 },
  surfaces: [{ x: 990, y: 760, width: 690, height: 200 }],
  slots: [
    { x: 1077, y: 760, scale: 0.58, layer: "mid", holds: ["surface"] },
    { x: 1247, y: 760, scale: 0.58, layer: "mid", holds: ["surface"] },
    { x: 1417, y: 760, scale: 0.58, layer: "mid", holds: ["surface"] },
    { x: 1587, y: 760, scale: 0.58, layer: "mid", holds: ["surface"] },
    { x: 1400, y: 360, scale: 0.5, layer: "back", holds: ["wall"] },
  ],
  Back: () => (
    <>
      <Room wall="#e4f0f2" floor="#d3e2e4" />
      <rect x={WIDE.x} y="440" width={WIDE.width} height="200" fill="#cfe3e6" />
      <g transform="translate(150 150)" fill={C.red} opacity="0.75">
        <rect x="-22" y="-60" width="44" height="120" rx="8" />
        <rect x="-60" y="-22" width="120" height="44" rx="8" />
      </g>
      <rect x="1700" y="40" width="300" height="10" rx="5" fill={C.steelDark} />
      <path d="M1720 50 Q1750 300 1730 620 L1960 620 L1960 50 Z" fill="#a9cfd4" opacity="0.6" />
      {/* The hook the wall's prop hangs from. */}
      <circle cx="1400" cy="171" r="8" fill={C.steelDark} />
    </>
  ),
  Mid: () => (
    <g data-support="counter">
      {/* The examination counter, its cabinet doors below. */}
      <rect x="1010" y="780" width="650" height="180" fill="#f4f7f7" stroke="#a9c2c6" strokeWidth="5" />
      {[0, 1, 2, 3].map((n) => (
        <rect key={n} x={1024 + n * 158} y="800" width="148" height="140" rx="8" fill="none" stroke="#a9c2c6" strokeWidth="4" />
      ))}
      <rect x="990" y="760" width="690" height="24" rx="8" fill={C.steel} />
    </g>
  ),
};

const classroom: Layout = {
  figure: { x: 480, y: 1000 },
  surfaces: [{ x: 990, y: 800, width: 690, height: 136 }],
  slots: [
    { x: 1077, y: 800, scale: 0.58, layer: "mid", holds: ["surface"] },
    { x: 1247, y: 800, scale: 0.58, layer: "mid", holds: ["surface"] },
    { x: 1417, y: 800, scale: 0.58, layer: "mid", holds: ["surface"] },
    { x: 1587, y: 800, scale: 0.58, layer: "mid", holds: ["surface"] },
  ],
  Back: () => (
    <>
      <Room wall="#f3e3c3" floor="#c99a6a" />
      {/* The board, with chalk lines and nothing written that could be read. */}
      <rect x="660" y="70" width="780" height="370" rx="14" fill={C.deskEdge} />
      <rect x="680" y="90" width="740" height="330" rx="8" fill={C.board} />
      {[0, 1, 2].map((row) => (
        <line key={row} x1="740" y1={160 + row * 70} x2={1180 - row * 120} y2={160 + row * 70} stroke={C.panel} strokeWidth="8" strokeLinecap="round" opacity="0.5" />
      ))}
      <circle cx="1300" cy="250" r="70" fill="none" stroke={C.panel} strokeWidth="8" opacity="0.4" />
    </>
  ),
  Mid: () => (
    <g data-support="table">
      <rect x="1010" y="816" width="650" height="120" fill={C.deskEdge} />
      <rect x="990" y="800" width="690" height="20" rx="6" fill="#c98f56" />
    </g>
  ),
};

const site: Layout = {
  figure: { x: 520, y: 1010 },
  surfaces: [],
  // Two rows: small near the hills, larger in front.
  slots: [
    { x: 1150, y: 740, scale: 0.5, layer: "back", holds: ["floor"] },
    { x: 1700, y: 1060, scale: 0.75, layer: "front", holds: ["floor"] },
    { x: 1500, y: 740, scale: 0.5, layer: "back", holds: ["floor"] },
    { x: 1200, y: 1060, scale: 0.75, layer: "front", holds: ["floor"] },
  ],
  Back: ({ frame }) => (
    <>
      <rect x={WIDE.x} y="-40" width={WIDE.width} height="800" fill={C.sky} />
      <circle cx="220" cy="170" r="90" fill={C.soft} opacity="0.8" />
      {/* Clouds drift from the frame alone. */}
      {[0, 1].map((n) => (
        <ellipse key={n} cx={((900 + n * 700 + frame * 0.8) % 2300) - 160} cy={110 + n * 90} rx="120" ry="34" fill={C.panel} opacity="0.85" />
      ))}
      <path d="M-160 640 Q300 540 700 610 Q1100 680 1500 590 Q1800 540 2080 610 L2080 760 L-160 760 Z" fill="#a7c48a" />
      <path d="M-160 720 Q600 690 1200 710 Q1700 725 2080 700 L2080 1120 L-160 1120 Z" fill="#8fb36f" />
      <path d="M620 1120 L900 712 L960 712 L1100 1120 Z" fill="#c9a77c" opacity="0.8" />
    </>
  ),
  Mid: () => (
    <>
      {[150, 1250, 1900].map((x) => (
        <path key={x} d={`M${x} 960 l-14 -40 M${x} 960 l0 -48 M${x} 960 l14 -40`} stroke={C.leaf} strokeWidth="8" strokeLinecap="round" />
      ))}
    </>
  ),
};

const generic: Layout = {
  figure: { x: 520, y: 1000 },
  surfaces: [{ x: 900, y: 798, width: 695, height: 188 }],
  slots: [
    { x: 1000, y: 798, scale: 0.65, layer: "mid", holds: ["surface"] },
    { x: 1500, y: 798, scale: 0.65, layer: "mid", holds: ["surface"] },
    { x: 1720, y: 1060, scale: 0.66, layer: "front", holds: ["floor"] },
    { x: 1760, y: 740, scale: 0.5, layer: "back", holds: ["floor"] },
    { x: 1440, y: 400, scale: 0.5, layer: "back", holds: ["wall"] },
  ],
  Back: () => (
    <>
      <Room wall="#efe4d4" floor="#d2b48e" />
      <Window x={80} y={60} />
      <rect x="1600" y="90" width="200" height="150" rx="8" fill={C.panel} stroke={C.deskEdge} strokeWidth="8" />
      <path d="M1620 220 L1680 150 L1730 200 L1760 170 L1780 220 Z" fill={C.soft} opacity="0.6" />
      <ellipse cx="1200" cy="900" rx="560" ry="90" fill={C.soft} opacity="0.3" />
    </>
  ),
  Mid: () => (
    <g data-support="table">
      {[1000, 1500].map((x) => (
        <rect key={x} x={x - 14} y="810" width="28" height="160" fill={C.laptop} />
      ))}
      <ellipse cx="1250" cy="972" rx="340" ry="14" fill={C.laptop} opacity="0.4" />
      <ellipse cx="1247" cy="810" rx="347" ry="12" fill="#a07a55" />
    </g>
  ),
};

const LAYOUTS = new Map<string, Layout>([
  ["office", office],
  ["lab", lab],
  ["clinic", clinic],
  ["classroom", classroom],
  ["site", site],
  ["generic", generic],
]);

/** How a catalog setting is staged; one without a layout gets the generic room. */
export const layoutOf = (setting: string) => LAYOUTS.get(setting) ?? generic;
