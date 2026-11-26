import type { ReactNode } from "react";
import { SCENE_COLORS as C } from "./theme";

// One backdrop per setting of the catalog (settings.json). Each has a wall or sky above, and a surface
// from y 790 down that the figure stands behind. Decoration stays high on the wall or far left, clear
// of the figure (x 380 to 670) and of the props beside it (x 880 to 1800, from y 420 down).
const Surface = ({ top, edge }: { top: string; edge: string }) => (
  <>
    <rect x="0" y="790" width="1920" height="290" fill={top} />
    <rect x="0" y="790" width="1920" height="18" fill={edge} />
  </>
);

// The desk room every scene was drawn in before settings existed, unchanged.
const Office = () => (
  <>
    <rect width="1920" height="1080" fill={C.wall} />
    {/* High on the wall, so the companion's head never overlaps it. */}
    <rect x="70" y="40" width="160" height="200" rx="12" fill={C.panel} opacity="0.6" />
    <circle cx="1780" cy="150" r="70" fill={C.soft} opacity="0.25" />
    <Surface top={C.desk} edge={C.deskEdge} />
  </>
);

const Lab = () => (
  <>
    <rect width="1920" height="1080" fill="#e4ebe3" />
    {/* Tiles, and a shelf of bottles. */}
    {[0, 1, 2, 3].map((row) => (
      <line key={row} x1="0" y1={120 + row * 160} x2="1920" y2={120 + row * 160} stroke={C.panel} strokeWidth="6" />
    ))}
    <rect x="1040" y="250" width="700" height="16" rx="6" fill={C.steelDark} />
    {[0, 1, 2, 3, 4].map((n) => (
      <rect key={n} x={1080 + n * 130} y={170 - (n % 2) * 30} width="60" height={80 + (n % 2) * 30} rx="14" fill={[C.water, C.leaf, C.soft][n % 3]} opacity="0.6" />
    ))}
    <Surface top={C.steel} edge={C.steelDark} />
  </>
);

const Clinic = () => (
  <>
    <rect width="1920" height="1080" fill="#e4f0f2" />
    <rect x="0" y="560" width="1920" height="230" fill="#cfe3e6" />
    {/* A cross on the wall and a curtain rail with its curtain. */}
    <g transform="translate(150 150)" fill={C.red} opacity="0.75">
      <rect x="-22" y="-60" width="44" height="120" rx="8" />
      <rect x="-60" y="-22" width="120" height="44" rx="8" />
    </g>
    <rect x="1500" y="40" width="380" height="10" rx="5" fill={C.steelDark} />
    <path d="M1520 50 Q1560 220 1530 360 L1880 360 Q1850 220 1880 50 Z" fill="#a9cfd4" opacity="0.6" />
    <Surface top="#f4f7f7" edge="#a9c2c6" />
  </>
);

const Classroom = () => (
  <>
    <rect width="1920" height="1080" fill="#f3e3c3" />
    {/* The board, above the props, with chalk lines and nothing written that could be read. */}
    <rect x="760" y="60" width="1080" height="290" rx="14" fill={C.deskEdge} />
    <rect x="780" y="80" width="1040" height="250" rx="8" fill={C.board} />
    {[0, 1, 2].map((row) => (
      <line key={row} x1="840" y1={140 + row * 60} x2={1400 - row * 150} y2={140 + row * 60} stroke={C.panel} strokeWidth="8" strokeLinecap="round" opacity="0.5" />
    ))}
    <circle cx="1650" cy="200" r="70" fill="none" stroke={C.panel} strokeWidth="8" opacity="0.4" />
    <Surface top="#c98f56" edge="#9c6a3a" />
  </>
);

const Site = ({ frame }: { frame: number }) => (
  <>
    <rect width="1920" height="1080" fill={C.sky} />
    <circle cx="200" cy="170" r="90" fill={C.soft} opacity="0.8" />
    {/* Clouds drift from the frame alone. */}
    {[0, 1].map((n) => (
      <ellipse key={n} cx={((900 + n * 700 + frame * 0.6) % 2200) - 140} cy={110 + n * 90} rx="120" ry="34" fill={C.panel} opacity="0.85" />
    ))}
    <path d="M0 640 Q300 520 700 610 Q1100 690 1500 580 Q1750 520 1920 600 L1920 790 L0 790 Z" fill="#a7c48a" />
    <Surface top={C.soil} edge="#7d5534" />
  </>
);

const Generic = () => (
  <>
    <rect width="1920" height="1080" fill="#efe4d4" />
    {/* A window and a framed picture. */}
    <rect x="80" y="60" width="240" height="210" rx="10" fill={C.sky} stroke={C.panel} strokeWidth="12" />
    <line x1="200" y1="60" x2="200" y2="270" stroke={C.panel} strokeWidth="10" />
    <rect x="1600" y="90" width="200" height="150" rx="8" fill={C.panel} stroke={C.deskEdge} strokeWidth="8" />
    <path d="M1620 220 L1680 150 L1730 200 L1760 170 L1780 220 Z" fill={C.soft} opacity="0.6" />
    <Surface top="#c9a27a" edge="#a07a55" />
  </>
);

const BACKDROPS = new Map<string, (props: { frame: number }) => ReactNode>([
  ["office", Office],
  ["lab", Lab],
  ["clinic", Clinic],
  ["classroom", Classroom],
  ["site", Site],
  ["generic", Generic],
]);

/** The backdrop of a catalog setting; one without a drawing gets the generic room. */
export const BackdropView = ({ setting, frame }: { setting: string; frame: number }) => {
  const Backdrop = BACKDROPS.get(setting) ?? Generic;
  return <Backdrop frame={frame} />;
};
