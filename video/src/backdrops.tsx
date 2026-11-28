import type { ReactNode } from "react";
import { SCENE_COLORS as C } from "./theme";

// How each setting of the catalog (settings.json) is staged: a back layer (wall or sky, floor, what
// hangs on the wall, and one piece that makes the place recognisable), a middle layer (furniture), where
// the figure stands, and the places for props. Every prop is drawn at one size wherever it stands, by
// what holds it (SCALE), and a floor prop stands on the floor in front, never pushed back to the wall.
// Each setting has, for each placement its props use, as many places as a scene can show of them (3).
// The furniture is split around the middle of the frame, where the figure and a companion stand, so
// the figure can stand left or right of the prop it is about. No two places, nor a place and the
// furniture, meet even while a prop comes in or leaves (tests/scenes.test.tsx). The component decides
// all of it; the model only names the setting and props.
// Layers move at different speeds under the camera, so each prop sits in the layer of what holds it.
// holds lists the placement of the catalog (floor, surface, wall) a slot takes, by what the backdrop
// draws under it. surfaces are the boxes of the furniture that holds props, which the figure never
// stands in front of.
export type Layer = "back" | "mid" | "front";
export type Slot = { x: number; y: number; scale: number; layer: Layer; holds: string[] };
export type Box = { x: number; y: number; width: number; height: number };
type Part = (props: { frame: number }) => ReactNode;
export type Layout = { figure: { x: number; y: number }; slots: Slot[]; surfaces: Box[]; Back: Part; Mid: Part };

// The one size a prop is drawn at, by what holds it, in every place of every setting.
const SCALE: Record<string, number> = { surface: 0.8, floor: 0.9, wall: 0.55 };
const LAYER: Record<string, Layer> = { surface: "mid", floor: "front", wall: "back" };
// Floor props stand this low, in front of the figure's feet.
const FLOOR = 1050;
const place = (holds: "surface" | "floor" | "wall", x: number, y: number): Slot => ({ x, y, scale: SCALE[holds], layer: LAYER[holds], holds: [holds] });

// Wider than the frame, so the camera's drift never shows an edge.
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
/** A table or desk: its top at y from x across width, an apron below, and two legs to the floor at foot. */
const Table = ({ x, y, width, top, apron, legs, foot = y + 244 }: { x: number; y: number; width: number; top: string; apron: string; legs: string; foot?: number }) => (
  <>
    <rect x={x + 16} y={y + 24} width={width - 32} height={Math.min(140, foot - y - 60)} fill={apron} />
    <rect x={x + 26} y={y + 24} width="26" height={foot - y - 24} fill={legs} />
    <rect x={x + width - 52} y={y + 24} width="26" height={foot - y - 24} fill={legs} />
    <rect x={x} y={y} width={width} height="26" rx="8" fill={top} />
  </>
);

// An office: a chart or server on the floor at the left, the figure's room, the desk, a floor place at the right.
const office: Layout = {
  figure: { x: 810, y: 1000 },
  surfaces: [{ x: 857, y: 720, width: 672, height: 244 }],
  slots: [place("surface", 969, 720), place("surface", 1193, 720), place("surface", 1417, 720), place("floor", 235, FLOOR), place("floor", 1685, FLOOR)],
  Back: () => (
    <>
      <Room wall={C.wall} floor="#dcb98f" />
      <Window x={420} y={90} />
      <rect x="1040" y="70" width="160" height="200" rx="12" fill={C.panel} opacity="0.6" />
      <circle cx="1560" cy="170" r="60" fill={C.soft} opacity="0.25" />
    </>
  ),
  Mid: () => (
    <g data-surface="desk">
      <Table x={857} y={720} width={672} top={C.desk} apron={C.deskEdge} legs={C.laptop} />
    </g>
  ),
};

// A lab: a bench with two places at the left, the figure's room with the shelf above, a small table and the tank at the right.
const lab: Layout = {
  figure: { x: 1010, y: 1000 },
  surfaces: [
    { x: 80, y: 720, width: 480, height: 240 },
    { x: 1255, y: 720, width: 260, height: 240 },
  ],
  slots: [place("surface", 205, 720), place("surface", 433, 720), place("surface", 1385, 720), place("floor", 1658, FLOOR)],
  Back: () => (
    <>
      <Room wall="#e4ebe3" floor="#c3cccb" />
      {[0, 1, 2].map((row) => (
        <line key={row} x1={WIDE.x} y1={160 + row * 160} x2="2080" y2={160 + row * 160} stroke={C.panel} strokeWidth="6" />
      ))}
      <rect x="640" y="250" width="640" height="16" rx="6" fill={C.steelDark} />
      {[0, 1, 2, 3, 4].map((n) => (
        <rect key={n} x={680 + n * 120} y={170 - (n % 2) * 30} width="56" height={80 + (n % 2) * 30} rx="14" fill={[C.water, C.leaf, C.soft][n % 3]} opacity="0.6" />
      ))}
    </>
  ),
  Mid: () => (
    <g data-surface="bench">
      <rect x="100" y="744" width="440" height="216" fill={C.steelDark} />
      {[0, 1].map((n) => (
        <rect key={n} x={116 + n * 208} y="770" width="200" height="80" rx="6" fill={C.steel} />
      ))}
      <rect x="80" y="720" width="480" height="26" rx="6" fill={C.steel} />
      <rect x="1275" y="744" width="220" height="216" fill={C.steelDark} />
      <rect x="1291" y="770" width="188" height="80" rx="6" fill={C.steel} />
      <rect x="1255" y="720" width="260" height="26" rx="6" fill={C.steel} />
    </g>
  ),
};

// A clinic: a counter with two places at the left, the bed against the wall in the middle with the
// light box above it, and a cart at the right.
const clinic: Layout = {
  figure: { x: 1150, y: 1000 },
  surfaces: [
    { x: 85, y: 760, width: 490, height: 200 },
    { x: 1470, y: 760, width: 260, height: 200 },
  ],
  slots: [place("surface", 215, 760), place("surface", 443, 760), place("surface", 1600, 760), place("wall", 1000, 340)],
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
      <circle cx="1000" cy="132" r="8" fill={C.steelDark} />
      {/* The examination bed against the wall: headboard, mattress, pillow, legs. */}
      <g data-scenery="bed">
        <rect x="690" y="520" width="30" height="230" rx="10" fill={C.steelDark} />
        <rect x="720" y="610" width="520" height="56" rx="18" fill="#f4f7f7" stroke="#a9c2c6" strokeWidth="5" />
        <rect x="740" y="590" width="130" height="36" rx="16" fill={C.panel} />
        <rect x="740" y="666" width="16" height="90" fill={C.steelDark} />
        <rect x="1210" y="666" width="16" height="90" fill={C.steelDark} />
      </g>
    </>
  ),
  Mid: () => (
    <g data-support="counter">
      {/* The examination counter, its cabinet doors below, and the cart on wheels. */}
      <rect x="105" y="780" width="450" height="180" fill="#f4f7f7" stroke="#a9c2c6" strokeWidth="5" />
      {[0, 1].map((n) => (
        <rect key={n} x={119 + n * 214} y="800" width="204" height="140" rx="8" fill="none" stroke="#a9c2c6" strokeWidth="4" />
      ))}
      <rect x="85" y="760" width="490" height="24" rx="8" fill={C.steel} />
      <rect x="1470" y="760" width="260" height="16" rx="6" fill={C.steel} />
      <rect x="1484" y="880" width="232" height="12" rx="6" fill={C.steel} />
      <rect x="1490" y="776" width="12" height="160" fill={C.steelDark} />
      <rect x="1698" y="776" width="12" height="160" fill={C.steelDark} />
      <circle cx="1496" cy="948" r="12" fill={C.laptop} />
      <circle cx="1704" cy="948" r="12" fill={C.laptop} />
    </g>
  ),
};

// A classroom: a small table at the left, the board in the middle, where the figure teaches, and a
// long table at the right.
const classroom: Layout = {
  figure: { x: 1050, y: 1000 },
  surfaces: [
    { x: 120, y: 800, width: 300, height: 136 },
    { x: 1250, y: 800, width: 490, height: 136 },
  ],
  slots: [place("surface", 260, 800), place("surface", 1380, 800), place("surface", 1608, 800)],
  Back: () => (
    <>
      <Room wall="#f3e3c3" floor="#c99a6a" />
      {/* The board, with chalk lines and nothing written that could be read. */}
      <rect x="520" y="60" width="780" height="330" rx="14" fill={C.deskEdge} />
      <rect x="540" y="80" width="740" height="290" rx="8" fill={C.board} />
      {[0, 1, 2].map((row) => (
        <line key={row} x1="600" y1={140 + row * 70} x2={1040 - row * 120} y2={140 + row * 70} stroke={C.panel} strokeWidth="8" strokeLinecap="round" opacity="0.5" />
      ))}
      <circle cx="1160" cy="220" r="70" fill="none" stroke={C.panel} strokeWidth="8" opacity="0.4" />
    </>
  ),
  Mid: () => (
    <g data-support="table">
      <Table x={120} y={800} width={300} top="#c98f56" apron={C.deskEdge} legs={C.deskEdge} foot={1000} />
      <Table x={1250} y={800} width={490} top="#c98f56" apron={C.deskEdge} legs={C.deskEdge} foot={1000} />
    </g>
  ),
};

// A building site: three places on the ground, one at the left and two at the right of the path.
const site: Layout = {
  figure: { x: 1000, y: 1010 },
  surfaces: [],
  slots: [place("floor", 240, 1060), place("floor", 1250, 1060), place("floor", 1681, 1060)],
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
      {[560, 1450].map((x) => (
        <path key={x} d={`M${x} 960 l-14 -40 M${x} 960 l0 -48 M${x} 960 l14 -40`} stroke={C.leaf} strokeWidth="8" strokeLinecap="round" />
      ))}
    </>
  ),
};

// Any other room: a floor place at the left, the figure's room under the clock, the table, a floor place at the right.
const generic: Layout = {
  figure: { x: 880, y: 1000 },
  surfaces: [{ x: 1059, y: 798, width: 488, height: 188 }],
  slots: [place("surface", 1189, 798), place("surface", 1417, 798), place("floor", 235, FLOOR), place("floor", 1685, FLOOR), place("wall", 760, 340)],
  Back: () => (
    <>
      <Room wall="#efe4d4" floor="#d2b48e" />
      <Window x={80} y={60} />
      <rect x="1240" y="90" width="200" height="150" rx="8" fill={C.panel} stroke={C.deskEdge} strokeWidth="8" />
      <path d="M1260 220 L1320 150 L1370 200 L1400 170 L1420 220 Z" fill={C.soft} opacity="0.6" />
      <ellipse cx="900" cy="900" rx="560" ry="90" fill={C.soft} opacity="0.3" />
    </>
  ),
  Mid: () => (
    <g data-support="table">
      {[1189, 1417].map((x) => (
        <rect key={x} x={x - 14} y="810" width="28" height="160" fill={C.laptop} />
      ))}
      <ellipse cx="1303" cy="972" rx="260" ry="14" fill={C.laptop} opacity="0.4" />
      <ellipse cx="1303" cy="810" rx="244" ry="12" fill="#a07a55" />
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
