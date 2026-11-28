import type { ReactNode } from "react";
import { SCENE_COLORS as C } from "./theme";

// The states past each prop's first two in the catalog (settings.json): what happened to it, the
// consequence a narration builds up to ("pero el cable se calienta"). Each reads at a glance, moves
// from the frame alone, and keeps to drawings.tsx's box: origin at the middle of its foot, within 280
// wide and 440 tall. Base is the prop's own drawing, for a consequence drawn over one of its states.
type Base = (props: { state: string; frame: number }) => ReactNode;
type Then = (props: { frame: number; Base: Base }) => ReactNode;

const wave = (frame: number, speed: number, size = 1) => Math.sin(frame / speed) * size;
const SMOKE = "#7d7a76";
const FIRE = "#e2502a";
const CHAR = "#3b2f2a";

/** Smoke or gas rising from x y, puff after puff. */
const Smoke = ({ x, y, frame, size = 16, color = SMOKE, rise = 80 }: { x: number; y: number; frame: number; size?: number; color?: string; rise?: number }) => (
  <>
    {[0, 1, 2].map((n) => {
      const up = (frame * 1.6 + (n * rise) / 3) % rise;
      return <circle key={n} cx={x + wave(frame + n * 20, 10, 10)} cy={y - up} r={size + up / 5} fill={color} opacity={0.8 * (1 - up / rise)} />;
    })}
  </>
);

/** Heat shimmering up from x y. */
const Heat = ({ x, y, frame, width = 120 }: { x: number; y: number; frame: number; width?: number }) => (
  <g opacity={0.65 + wave(frame, 4, 0.3)} transform={`translate(0 ${-((frame * 2) % 24)})`}>
    {[-1, 0, 1].map((n) => (
      <path key={n} d={`M${x + (n * width) / 2} ${y} q14 -18 0 -36 q-14 -18 0 -36`} stroke={FIRE} strokeWidth="7" fill="none" strokeLinecap="round" />
    ))}
  </g>
);

/** A spark that flickers at x y. */
const Spark = ({ x, y, frame, size = 30 }: { x: number; y: number; frame: number; size?: number }) =>
  frame % 10 < 6 ? (
    <path
      transform={`translate(${x} ${y}) rotate(${(frame * 37) % 360}) scale(${size / 30})`}
      d="M0 -30 L7 -7 L30 0 L7 7 L0 30 L-7 7 L-30 0 L-7 -7 Z"
      fill="#f9e08a"
      stroke={C.amber}
      strokeWidth="3"
    />
  ) : null;

/** A crack across glass or a surface. */
const Crack = ({ d, color = "white", width = 5 }: { d: string; color?: string; width?: number }) => (
  <path d={d} stroke={color} strokeWidth={width} fill="none" strokeLinejoin="round" strokeLinecap="round" />
);

/** Drops falling from x y over fall. */
const Drops = ({ x, y, fall, frame, color }: { x: number; y: number; fall: number; frame: number; color: string }) => (
  <>
    {[0, 1].map((n) => {
      const down = (frame * 3 + (n * fall) / 2) % fall;
      return <ellipse key={n} cx={x} cy={y + down} rx="9" ry="13" fill={color} opacity={1 - down / fall} />;
    })}
  </>
);

/** A white exclamation mark of this height, its foot at 0 0. */
const Alert = ({ size }: { size: number }) => (
  <>
    <rect x={-size / 10} y={-size} width={size / 5} height={size * 0.62} rx={size / 10} fill="white" />
    <circle cy={-size * 0.14} r={size / 9} fill="white" />
  </>
);

// The office.
const ComputerCrashed: Then = ({ frame, Base }) => (
  <>
    <Base state="off" frame={frame} />
    <rect x="-122" y="-302" width="244" height="164" rx="8" fill={frame % 16 < 8 ? C.red : "#8e2a20"} />
    <path d="M-40 -260 L40 -180 M40 -260 L-40 -180" stroke="white" strokeWidth="16" strokeLinecap="round" />
    <Smoke x={100} y={-330} frame={frame} rise={60} />
  </>
);

const PapersRejected: Then = ({ frame, Base }) => (
  <>
    <Base state="draft" frame={frame} />
    <g transform={`translate(40 -110) rotate(14) scale(${1 + wave(frame, 6, 0.06)})`}>
      <circle r="70" fill="none" stroke={C.red} strokeWidth="12" />
      <path d="M-34 -34 L34 34 M34 -34 L-34 34" stroke={C.red} strokeWidth="16" strokeLinecap="round" />
    </g>
  </>
);

const ChartSoaring: Then = ({ frame, Base }) => {
  const lift = wave(frame, 5, 14);
  return (
    <>
      <Base state="up" frame={frame} />
      <g transform={`translate(${lift / 2} ${-lift})`}>
        <path d="M-110 -150 L60 -340" stroke={C.amber} strokeWidth="26" strokeLinecap="round" />
        <path d="M100 -390 L18 -350 L84 -296 Z" fill={C.amber} stroke={C.amber} strokeWidth="10" strokeLinejoin="round" />
      </g>
    </>
  );
};

const PhoneMissed: Then = ({ frame, Base }) => (
  <>
    <Base state="idle" frame={frame} />
    <g transform={`translate(100 -200) scale(${1 + wave(frame, 4, 0.1)})`}>
      <circle cy="-36" r="46" fill={C.red} />
      <Alert size={64} />
    </g>
  </>
);

const ServerOverloaded: Then = ({ frame, Base }) => (
  <>
    <Base state="ok" frame={frame} />
    {[0, 1, 2, 3].map((n) => (
      <circle key={n} cx="50" cy={-316 + n * 88} r="14" fill={C.amber} opacity={(frame + n * 3) % 6 < 3 ? 1 : 0.4} />
    ))}
    <Heat x={0} y={-380} frame={frame} />
    <Smoke x={-40} y={-390} frame={frame} />
  </>
);

// The lab.
const CoilHot: Then = ({ frame, Base }) => (
  <>
    <ellipse cy="-170" rx="175" ry="85" fill={FIRE} opacity={0.3 + wave(frame, 4, 0.12)} />
    <Base state="off" frame={frame} />
    {[0, 1, 2, 3, 4, 5, 6, 7].map((n) => (
      <ellipse key={n} cx={-105 + n * 30} cy="-170" rx="11" ry="40" fill="none" stroke={FIRE} strokeWidth="9" />
    ))}
    <Heat x={0} y={-230} frame={frame} />
    <Smoke x={60} y={-240} frame={frame} />
  </>
);

const DewarBoilingOff: Then = ({ frame, Base }) => (
  <>
    <g transform={`translate(${wave(frame, 1.3, 5)} 0)`}>
      <Base state="warm" frame={frame} />
      <rect x="-90" y="-90" width="180" height="26" fill={C.red} opacity={frame % 14 < 7 ? 0.9 : 0.4} />
    </g>
    <Smoke x={0} y={-380} frame={frame} size={30} color="#cfd8dc" rise={60} />
    <Smoke x={-50} y={-370} frame={frame + 20} size={22} color={C.panel} rise={50} />
    <Smoke x={50} y={-370} frame={frame + 40} size={22} color={C.panel} rise={50} />
  </>
);

const PowerSupplyOverloaded: Then = ({ frame, Base }) => (
  <>
    <Base state="on" frame={frame} />
    <rect x="-104" y="-164" width="140" height="80" rx="8" fill="#3a1410" />
    <path d={`M-94 -124 ${[0, 1, 2, 3, 4, 5].map((n) => `L${-84 + n * 20} ${-124 + (n % 2 ? -1 : 1) * (28 + wave(frame + n * 5, 1.5, 8))}`).join(" ")}`} stroke={C.red} strokeWidth="6" fill="none" />
    <circle cx="84" cy="-124" r="20" fill={frame % 8 < 4 ? C.red : "#2b2b2b"} />
    <Spark x={80} y={-200} frame={frame} />
    <Spark x={-90} y={-196} frame={frame + 5} size={22} />
    <Smoke x={0} y={-200} frame={frame} />
  </>
);

const GaugeBroken: Then = ({ frame }) => (
  <>
    <rect x="-12" y="-110" width="24" height="110" fill={C.steelDark} />
    <rect x="-60" y="-18" width="120" height="18" rx="9" fill={C.steelDark} />
    <circle cy="-230" r="120" fill={C.panel} stroke={C.steelDark} strokeWidth="12" />
    <path d="M-80 -230 A80 80 0 0 1 80 -230" stroke={C.green} strokeWidth="14" fill="none" opacity="0.5" />
    <Crack d="M-100 -290 L-40 -250 L-60 -210 L10 -190 L30 -140 M-40 -250 L20 -300 L60 -280 M10 -190 L90 -200" color={C.ink} width={6} />
    <line x1="0" y1="-230" x2="0" y2="-320" stroke={C.ink} strokeWidth="10" strokeLinecap="round" transform={`rotate(${160 + wave(frame, 2, 30)} 0 -230)`} />
    <circle cy="-230" r="16" fill={C.ink} />
    <Spark x={90} y={-330} frame={frame} size={22} />
  </>
);

const FlaskBoilingOver: Then = ({ frame, Base }) => (
  <>
    <Base state="full" frame={frame} />
    <path d="M-30 -210 L-30 -320 L30 -320 L30 -210 Z" fill={C.water} opacity="0.85" />
    <path d={`M30 -340 Q60 -300 50 -230 Q120 -80 110 ${-30 + wave(frame, 6, 6)}`} stroke={C.water} strokeWidth="14" fill="none" strokeLinecap="round" />
    {[0, 1, 2, 3].map((n) => (
      <circle key={n} cx={-30 + n * 22} cy={-350 - Math.abs(wave(frame + n * 9, 3, 18))} r={16 + (n % 2) * 6} fill={C.panel} stroke={C.water} strokeWidth="4" />
    ))}
    <Drops x={110} y={-30} fall={30} frame={frame} color={C.water} />
  </>
);

// The clinic.
const HeartMonitorFlatline: Then = ({ frame }) => (
  <>
    <rect x="-12" y="-130" width="24" height="130" fill={C.steelDark} />
    <rect x="-60" y="-18" width="120" height="18" rx="9" fill={C.steelDark} />
    <rect x="-150" y="-350" width="300" height="230" rx="18" fill="#3a2020" stroke={frame % 16 < 8 ? C.red : "#3a2020"} strokeWidth="10" />
    <path d="M-130 -230 L130 -230" stroke={C.red} strokeWidth="8" />
    <circle cx={-130 + ((frame * 4) % 260)} cy="-230" r="9" fill={C.panel} />
    <circle cx="120" cy="-370" r="18" fill={C.red} opacity={frame % 8 < 4 ? 1 : 0.3} />
  </>
);

const ThermometerBroken: Then = ({ frame }) => (
  <>
    <path d="M-24 -40 L-24 -230 L-8 -250 L4 -226 L24 -244 L24 -40 Z" fill={C.panel} stroke={C.ink} strokeWidth="5" strokeLinejoin="round" />
    <rect x="-10" y="-120" width="20" height="80" rx="10" fill={C.red} />
    <circle cy="-46" r="42" fill={C.red} stroke={C.ink} strokeWidth="5" />
    <g transform={`translate(${40 + wave(frame, 8, 4)} -26) rotate(84)`}>
      <path d="M-24 0 L-24 -80 Q0 -100 24 -80 L24 0 L8 -14 L-6 6 Z" fill={C.panel} stroke={C.ink} strokeWidth="5" strokeLinejoin="round" />
    </g>
    <Drops x={0} y={-130} fall={60} frame={frame} color={C.red} />
    <ellipse cx="80" cy="-6" rx="50" ry="10" fill={C.red} opacity="0.7" />
  </>
);

const PillsSpilled: Then = ({ frame }) => (
  <>
    <g transform="translate(-40 -74) rotate(-80)">
      <rect x="-70" y="-110" width="140" height="180" rx="20" fill={C.amber} opacity="0.75" />
      <rect x="-56" y="-86" width="112" height="64" rx="8" fill={C.panel} />
      <path d="M-20 -54 L20 -54 M0 -74 L0 -34" stroke={C.red} strokeWidth="8" strokeLinecap="round" />
    </g>
    <rect x="70" y="-150" width="50" height="146" rx="10" fill={C.panel} stroke={C.ink} strokeWidth="4" transform="rotate(-20 95 -77)" />
    {[0, 1, 2, 3, 4].map((n) => (
      <ellipse key={n} cx={50 + n * 18} cy={-12 - (n % 2) * 10} rx="16" ry="10" fill={C.panel} stroke={C.ink} strokeWidth="3" />
    ))}
    <ellipse cx={120 + ((frame * 2) % 30)} cy="-12" rx="16" ry="10" fill={C.panel} stroke={C.ink} strokeWidth="3" transform={`rotate(${frame * 12} ${120 + ((frame * 2) % 30)} -12)`} />
  </>
);

const SyringeBroken: Then = ({ frame }) => (
  <>
    <g transform={`rotate(${-20 + wave(frame, 9, 3)} -60 -100)`}>
      <rect x="-150" y="-130" width="110" height="60" rx="10" fill={C.panel} stroke={C.steel} strokeWidth="5" />
      <rect x="-200" y="-112" width="50" height="24" fill={C.steelDark} />
      <path d="M-40 -130 L-30 -112 L-44 -96 L-34 -70" stroke={C.steel} strokeWidth="5" fill="none" />
    </g>
    <g transform={`rotate(${-36 + wave(frame, 9, 3)} 60 -60)`}>
      <rect x="10" y="-90" width="90" height="60" rx="10" fill={C.panel} stroke={C.steel} strokeWidth="5" />
      <line x1="100" y1="-60" x2="170" y2="-60" stroke={C.steelDark} strokeWidth="6" />
    </g>
    <Drops x={-10} y={-90} fall={80} frame={frame} color={C.leaf} />
    <ellipse cx="-10" cy="-6" rx="60" ry="10" fill={C.leaf} opacity="0.7" />
  </>
);

const XrayFracture: Then = ({ frame, Base }) => (
  <>
    <Base state="on" frame={frame} />
    <g transform="rotate(-35 0 -240)">
      <rect x="-20" y="-250" width="40" height="18" fill="#dff3f7" />
      <Crack d="M-24 -252 L-8 -240 L4 -256 L24 -236" color={C.red} width={6} />
    </g>
    <circle cy="-240" r={50 + wave(frame, 4, 8)} fill="none" stroke={C.red} strokeWidth="8" opacity="0.85" />
  </>
);

// The classroom.
const BookTorn: Then = ({ frame, Base }) => (
  <>
    <Base state="closed" frame={frame} />
    {[0, 1, 2].map((n) => {
      const up = (frame * 2 + n * 50) % 150;
      return (
        <rect
          key={n}
          x="-40"
          y="-30"
          width="80"
          height="100"
          rx="4"
          fill={C.panel}
          stroke={C.steel}
          strokeWidth="3"
          transform={`translate(${(n - 1) * 70 + wave(frame + n * 30, 12, 30)} ${-120 - up}) rotate(${frame * 4 + n * 120}) scale(0.7)`}
          opacity={1 - up / 170}
        />
      );
    })}
    <path d="M110 -90 L118 -74 L106 -60 L120 -40 L108 -20" stroke={C.panel} strokeWidth="8" fill="none" />
  </>
);

const GlobeFallen: Then = ({ frame }) => {
  const rock = wave(frame, 6, 10);
  return (
    <>
      <rect x="-82" y="-90" width="24" height="90" fill={C.steelDark} />
      <rect x="-140" y="-18" width="140" height="18" rx="9" fill={C.steelDark} />
      <path d="M-120 -120 A130 130 0 0 0 -10 -340" stroke={C.deskEdge} strokeWidth="10" fill="none" />
      <g transform={`translate(${60 + rock} -80) rotate(${rock * 3})`}>
        <circle r="80" fill={C.water} />
        <ellipse cx="20" cy="-24" rx="30" ry="22" fill={C.leaf} />
        <ellipse cx="-30" cy="26" rx="22" ry="30" fill={C.leaf} />
      </g>
    </>
  );
};

const LightbulbBurntOut: Then = ({ frame }) => (
  <>
    <circle cy="-250" r="90" fill="#6d6a66" stroke={C.ink} strokeWidth="5" />
    <ellipse cx="-20" cy="-280" rx="40" ry="30" fill={CHAR} opacity="0.6" />
    <Crack d="M40 -320 L20 -280 L46 -250 L24 -210" color={C.panel} width={5} />
    <path d="M-20 -200 L-8 -226 M20 -200 L10 -222" stroke={C.steelDark} strokeWidth="6" fill="none" />
    <rect x="-44" y="-160" width="88" height="70" rx="10" fill={C.steel} />
    <rect x="-60" y="-90" width="120" height="90" rx="12" fill={C.laptop} />
    <Smoke x={0} y={-350} frame={frame} rise={60} />
  </>
);

const ScrollBurning: Then = ({ frame, Base }) => (
  <>
    <Base state="open" frame={frame} />
    <path d="M-110 -120 L-80 -100 L-50 -130 L-10 -96 L30 -126 L70 -100 L110 -124 L110 -40 L-110 -40 Z" fill={CHAR} />
    {[-80, -20, 40, 90].map((x, n) => (
      <path
        key={x}
        d="M-22 0 Q-26 -40 0 -70 Q26 -40 22 0 Z"
        fill={n % 2 ? C.amber : FIRE}
        transform={`translate(${x} -100) scale(${0.8 + Math.abs(wave(frame + n * 7, 3, 0.4))})`}
      />
    ))}
  </>
);

const HourglassBroken: Then = ({ frame }) => (
  <>
    <rect x="-110" y="-360" width="220" height="24" rx="8" fill={C.deskEdge} />
    <rect x="-110" y="-24" width="220" height="24" rx="8" fill={C.deskEdge} />
    <path d="M-90 -336 L90 -336 L10 -180 L90 -24 L-90 -24 L-10 -180 Z" fill={C.glass} stroke={C.steel} strokeWidth="5" />
    <path d="M-60 -300 L60 -300 L20 -230 L-20 -230 Z" fill={C.soft} />
    <Crack d="M40 -300 L60 -270 L44 -250 L70 -230" color={C.ink} width={5} />
    <path d={`M66 -240 Q${110 + wave(frame, 4, 4)} -160 120 -24`} stroke={C.soft} strokeWidth="10" strokeDasharray="12 8" strokeDashoffset={-frame * 3} fill="none" />
    <path d="M70 -24 Q120 -80 170 -24 Z" fill={C.soft} />
  </>
);

// The site.
const TreeFallen: Then = ({ frame }) => (
  <>
    <path d="M-70 0 L-62 -70 L-50 -56 L-40 -80 L-34 -60 L-26 0 Z" fill="#8b5a2b" />
    <path d="M-30 -20 L130 -50 L134 -26 L-26 0 Z" fill="#8b5a2b" />
    <g fill={C.leaf}>
      <circle cx="150" cy="-70" r="60" />
      <circle cx="110" cy="-100" r="44" />
    </g>
    {[0, 1].map((n) => {
      const down = (frame * 1.5 + n * 60) % 120;
      return <ellipse key={n} cx={60 + n * 60 + wave(frame + n * 15, 6, 14)} cy={-260 + down} rx="14" ry="8" fill={C.leaf} transform={`rotate(${frame * 5} ${60 + n * 60} ${-260 + down})`} />;
    })}
  </>
);

const WindTurbineBroken: Then = ({ frame }) => (
  <>
    <path d="M-14 0 L-6 -270 L6 -270 L14 0 Z" fill={C.panel} stroke={C.steel} strokeWidth="3" />
    <g transform={`rotate(${20 + wave(frame, 3, 14)} 0 -270)`}>
      {[0, 120].map((angle) => (
        <path key={angle} d="M0 -270 Q16 -320 0 -380 Q-12 -320 0 -270 Z" fill={C.panel} stroke={C.steel} strokeWidth="3" transform={`rotate(${angle} 0 -270)`} />
      ))}
      <path d="M0 -270 Q10 -290 0 -300 Q-8 -290 0 -270 Z" fill={C.panel} stroke={C.steel} strokeWidth="3" transform="rotate(240 0 -270)" />
    </g>
    <circle cy="-270" r="14" fill={C.steelDark} />
    <path d="M30 -10 Q80 -30 130 -6 Q80 -14 30 -10 Z" fill={C.panel} stroke={C.steel} strokeWidth="3" />
    <Smoke x={10} y={-290} frame={frame} />
  </>
);

const SolarPanelCracked: Then = ({ frame, Base }) => (
  <>
    <Base state="idle" frame={frame} />
    <Crack d="M-90 -210 L-30 -180 L-50 -140 L10 -150 L40 -110 M-30 -180 L20 -230 L60 -210 M10 -150 L80 -190" color={C.panel} width={6} />
    <Spark x={40} y={-120} frame={frame} />
    <Spark x={-60} y={-200} frame={frame + 5} size={22} />
  </>
);

const BricksCollapsed: Then = ({ frame }) => {
  const tumble = (frame * 2) % 60;
  return (
    <>
      {[
        [-130, -48, 0],
        [-36, -48, 0],
        [58, -48, 0],
        [-90, -100, -8],
        [10, -96, 12],
        [-40, -150, 4],
      ].map(([x, y, angle]) => (
        <rect key={`${x} ${y}`} x={x} y={y} width="88" height="48" rx="4" fill={C.brick} transform={`rotate(${angle} ${x + 44} ${y + 24})`} />
      ))}
      <rect x="90" y={-220 + tumble * 2.4} width="88" height="48" rx="4" fill={C.brick} transform={`rotate(${tumble * 6} 134 ${-196 + tumble * 2.4})`} opacity={1 - tumble / 80} />
      <Smoke x={-40} y={-120} frame={frame} size={20} color="#c9b8a0" rise={60} />
    </>
  );
};

const SproutWilted: Then = ({ frame }) => (
  <>
    <ellipse cy="-10" rx="130" ry="36" fill="#7d5534" />
    <g transform={`rotate(${wave(frame, 20, 3)} 0 -20)`}>
      <path d="M0 -20 Q10 -200 90 -200 Q130 -190 120 -120" stroke="#9a8a4a" strokeWidth="12" fill="none" strokeLinecap="round" />
      <path d="M8 -120 Q-60 -110 -80 -60 Q-20 -80 8 -100 Z" fill="#a08a50" />
      <ellipse cx="118" cy="-110" rx="16" ry="30" fill="#b08540" />
    </g>
    <ellipse cx={-70 + wave(frame, 8, 20)} cy={-150 + ((frame * 1.5) % 120)} rx="16" ry="8" fill="#a08a50" />
  </>
);

// The generic room.
const BoxCrushed: Then = ({ frame }) => (
  <>
    <path d="M-140 0 L-130 -70 L-60 -50 L0 -80 L70 -56 L140 -76 L140 0 Z" fill="#c9955c" />
    <path d="M-130 -70 L-60 -50 L0 -80 L70 -56 L140 -76" stroke="#8a5f34" strokeWidth="6" fill="none" />
    <Crack d="M-60 -50 L-50 -10 M70 -56 L60 -14" color="#8a5f34" width={5} />
    <Smoke x={-100} y={-40} frame={frame} size={16} color="#c9b8a0" rise={50} />
    <Smoke x={110} y={-40} frame={frame + 30} size={16} color="#c9b8a0" rise={50} />
  </>
);

const LampBroken: Then = ({ frame }) => (
  <>
    <rect x="-80" y="-20" width="160" height="20" rx="10" fill={C.laptop} />
    <path d="M0 -20 L0 -150 L70 -200" stroke={C.laptop} strokeWidth="16" fill="none" strokeLinejoin="round" />
    <path d="M60 -20 L170 -20 L140 -110 L80 -110 Z" fill={C.deskEdge} transform="rotate(-24 120 -20)" />
    <Spark x={70} y={-200} frame={frame} />
    <Spark x={40} y={-170} frame={frame + 4} size={18} />
  </>
);

const ClockBroken: Then = ({ frame }) => (
  <>
    <path d="M-50 -100 L-80 0 M50 -100 L80 0" stroke={C.laptop} strokeWidth="12" strokeLinecap="round" />
    <circle cy="-220" r="130" fill={C.panel} stroke={C.ink} strokeWidth="12" />
    <Crack d="M-110 -280 L-40 -240 L-70 -190 L0 -170 L40 -110 M-40 -240 L10 -300 L60 -270" color={C.ink} width={5} />
    <line x1="0" y1="-220" x2="0" y2="-150" stroke={C.ink} strokeWidth="12" strokeLinecap="round" transform={`rotate(${wave(frame, 5, 12)} 0 -220)`} />
    <line x1="0" y1="-220" x2="0" y2="-120" stroke={C.ink} strokeWidth="8" strokeLinecap="round" transform={`rotate(${20 + wave(frame, 4, 16)} 0 -220)`} />
    <path d={`M90 -320 l20 -20 l-30 -10 l30 -14 l-30 -10 l${20 + wave(frame, 3, 8)} -20`} stroke={C.steelDark} strokeWidth="6" fill="none" strokeLinejoin="round" />
    <circle cy="-220" r="12" fill={C.ink} />
  </>
);

const ScaleOverloaded: Then = ({ frame }) => {
  const tilt = -26 + wave(frame, 3, 3);
  return (
    <>
      <rect x="-80" y="-24" width="160" height="24" rx="10" fill={C.laptop} />
      <rect x="-10" y="-320" width="20" height="300" fill={C.laptop} />
      <g transform={`rotate(${tilt} 0 -310)`}>
        <rect x="-130" y="-318" width="260" height="16" rx="8" fill={C.laptop} />
        {[-120, 120].map((x) => (
          <g key={x} transform={`rotate(${-tilt} ${x} -300)`}>
            <path d={`M${x} -300 L${x - 60} -180 M${x} -300 L${x + 60} -180`} stroke={C.steelDark} strokeWidth="4" />
            <path d={`M${x - 75} -180 L${x + 75} -180 Q${x} -130 ${x - 75} -180 Z`} fill={C.amber} />
            {x < 0 && <rect x={x - 55} y="-290" width="110" height="105" rx="10" fill={C.steelDark} />}
          </g>
        ))}
      </g>
      <Crack d="M-10 -200 L6 -180 L-8 -160" color={C.red} width={5} />
    </>
  );
};

const SignWarning: Then = ({ frame }) => (
  <g transform={`rotate(${wave(frame, 14, 3)} 0 0)`}>
    <rect x="-10" y="-160" width="20" height="160" fill={C.deskEdge} />
    <path d="M0 -390 L130 -150 L-130 -150 Z" fill={C.amber} stroke={frame % 16 < 8 ? C.red : C.amber} strokeWidth="12" strokeLinejoin="round" />
    <g transform="translate(0 -180)">
      <Alert size={150} />
    </g>
  </g>
);

/** The drawing of a prop's consequence state, by `prop:state` as the catalog names them. */
export const CONSEQUENCES = new Map<string, Then>([
  ["computer:crashed", ComputerCrashed],
  ["papers:rejected", PapersRejected],
  ["chart:soaring", ChartSoaring],
  ["phone:missed", PhoneMissed],
  ["server:overloaded", ServerOverloaded],
  ["coil:hot", CoilHot],
  ["dewar:boiling_off", DewarBoilingOff],
  ["power_supply:overloaded", PowerSupplyOverloaded],
  ["gauge:broken", GaugeBroken],
  ["flask:boiling_over", FlaskBoilingOver],
  ["heart_monitor:flatline", HeartMonitorFlatline],
  ["thermometer:broken", ThermometerBroken],
  ["pills:spilled", PillsSpilled],
  ["syringe:broken", SyringeBroken],
  ["xray:fracture", XrayFracture],
  ["book:torn", BookTorn],
  ["globe:fallen", GlobeFallen],
  ["lightbulb:burnt_out", LightbulbBurntOut],
  ["scroll:burning", ScrollBurning],
  ["hourglass:broken", HourglassBroken],
  ["tree:fallen", TreeFallen],
  ["wind_turbine:broken", WindTurbineBroken],
  ["solar_panel:cracked", SolarPanelCracked],
  ["bricks:collapsed", BricksCollapsed],
  ["sprout:wilted", SproutWilted],
  ["box:crushed", BoxCrushed],
  ["lamp:broken", LampBroken],
  ["clock:broken", ClockBroken],
  ["scale:overloaded", ScaleOverloaded],
  ["sign:warning", SignWarning],
]);
