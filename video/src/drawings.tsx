import type { ReactNode } from "react";
import { CONSEQUENCES } from "./consequences";
import { SCENE_COLORS as C } from "./theme";

// The props of the catalog (settings.json), one small drawing each. A drawing's origin is the middle
// of its foot on whatever it stands on; it stays within 280 wide and 440 tall, and animates from the
// frame alone: each prop moves in at least one of its states. The second state in the catalog is the one each drawing shows as "changed";
// the states past it show a consequence, drawn in consequences.tsx.
type Drawing = (props: { state: string; frame: number }) => ReactNode;

const wave = (frame: number, speed: number, size = 1) => Math.sin(frame / speed) * size;
const Stand = ({ y, width = 120 }: { y: number; width?: number }) => (
  <>
    <rect x="-12" y={y} width="24" height={-y} fill={C.steelDark} />
    <rect x={-width / 2} y="-18" width={width} height="18" rx="9" fill={C.steelDark} />
  </>
);
const Check = ({ size }: { size: number }) => (
  <path d={`M${-size} 0 L${-size / 3} ${size * 0.7} L${size} ${-size * 0.6}`} stroke="white" strokeWidth={size / 3} fill="none" strokeLinecap="round" />
);
const Cross = ({ size }: { size: number }) => (
  <path d={`M${-size} ${-size} L${size} ${size} M${size} ${-size} L${-size} ${size}`} stroke="white" strokeWidth={size / 3} strokeLinecap="round" />
);

// The office: software, business and processes.
const Computer: Drawing = ({ state, frame }) => (
  <>
    <rect x="-140" y="-320" width="280" height="200" rx="16" fill={C.laptop} />
    <rect x="-122" y="-302" width="244" height="164" rx="8" fill={state === "on" ? C.panel : "#3a3029"} />
    {state === "on" &&
      [C.green, C.accent, C.soft, C.green].map((color, n) => (
        <rect key={n} x={-100 + (n % 2) * 30} y={-282 + n * 36} width={[150, 120, 90, 60][n]} height="16" rx="8" fill={color} />
      ))}
    {state === "on" && frame % 30 < 15 && <rect x="-10" y="-174" width="12" height="22" fill={C.ink} />}
    <rect x="-20" y="-120" width="40" height="90" fill={C.laptop} />
    <rect x="-90" y="-30" width="180" height="30" rx="10" fill={C.laptop} />
  </>
);

const Papers: Drawing = ({ state, frame }) => (
  <>
    {[2, 1, 0].map((n) => (
      <rect key={n} x={-110 + n * 12} y={-260 + n * 10} width="220" height="260" rx="10" fill={C.panel} stroke={C.deskEdge} strokeWidth="4" />
    ))}
    {[0, 1, 2, 3].map((n) => (
      <rect key={n} x="-80" y={-220 + n * 44} width={n === 3 ? 90 : 160} height="14" rx="7" fill={C.ink} opacity="0.3" />
    ))}
    {state === "approved" ? (
      <g transform={`translate(60 -70) rotate(-12) scale(${1 + wave(frame, 6, 0.06)})`}>
        <circle r="52" fill={C.green} />
        <Check size={26} />
      </g>
    ) : (
      <rect x="20" y="-90" width="110" height="20" rx="10" fill={C.amber} transform="rotate(-30 75 -80)" />
    )}
  </>
);

const Chart: Drawing = ({ state, frame }) => {
  const heights = (state === "down" ? [170, 130, 90, 50] : [50, 90, 130, 170]).map((height, n) => (n === 3 ? height + wave(frame, 9, 12) : height));
  const color = state === "down" ? C.red : C.green;
  return (
    <>
      <path d="M-90 -110 L-130 0 M90 -110 L130 0" stroke={C.deskEdge} strokeWidth="12" strokeLinecap="round" />
      <rect x="-140" y="-360" width="280" height="260" rx="12" fill={C.panel} stroke={C.deskEdge} strokeWidth="6" />
      {heights.map((height, n) => (
        <rect key={n} x={-110 + n * 58} y={-120 - height} width="40" height={height} rx="6" fill={color} />
      ))}
    </>
  );
};

const Phone: Drawing = ({ state, frame }) => {
  const ringing = state === "ringing";
  return (
    <>
      <path d="M-120 0 L-90 -110 L90 -110 L120 0 Z" fill={C.laptop} />
      <circle cy="-60" r="26" fill={C.panel} opacity="0.5" />
      <g transform={`rotate(${ringing ? wave(frame, 1.5, 9) : 0} 0 -120) translate(0 ${ringing ? -14 : 0})`}>
        <path d="M-130 -110 Q-130 -160 -80 -160 L80 -160 Q130 -160 130 -110 L90 -110 L80 -130 L-80 -130 L-90 -110 Z" fill={C.accent} />
      </g>
      {ringing &&
        [0, 1].map((n) => (
          <path key={n} d={`M${150 + n * 30} ${-200 - n * 20} q${30 + n * 10} 50 0 100`} stroke={C.amber} strokeWidth="8" fill="none" strokeLinecap="round" opacity={0.5 + wave(frame, 4, 0.5)} />
        ))}
    </>
  );
};

const Server: Drawing = ({ state, frame }) => (
  <>
    <rect x="-100" y="-370" width="200" height="370" rx="14" fill={C.laptop} />
    {[0, 1, 2, 3].map((n) => (
      <g key={n}>
        <rect x="-80" y={-350 + n * 88} width="160" height="68" rx="8" fill="#3a3029" />
        <circle cx="50" cy={-316 + n * 88} r="12" fill={state === "failed" ? C.red : C.green} opacity={state === "failed" ? (frame % 20 < 10 ? 0.3 : 1) : (frame + n * 7) % 24 < 12 ? 1 : 0.5} />
        <rect x="-62" y={-322 + n * 88} width="70" height="12" rx="6" fill={C.steel} />
      </g>
    ))}
  </>
);

// The lab: science, engineering and how things work.
const Coil: Drawing = ({ state, frame }) => {
  const on = state === "on";
  const wire = on ? C.amber : "#a86a3a";
  return (
    <>
      <path d="M-100 -120 L-100 0 M100 -120 L100 0" stroke={C.steelDark} strokeWidth="14" />
      {on && <ellipse cy="-170" rx="170" ry="80" fill={C.soft} opacity={0.25 + wave(frame, 6, 0.1)} />}
      <rect x="-140" y="-200" width="280" height="60" rx="30" fill={C.glass} stroke={C.steel} strokeWidth="4" />
      {[0, 1, 2, 3, 4, 5, 6, 7].map((n) => (
        <ellipse key={n} cx={-105 + n * 30} cy="-170" rx="11" ry="40" fill="none" stroke={wire} strokeWidth="9" />
      ))}
      <path
        d="M-105 -130 Q-130 -40 -60 -20 M105 -130 Q130 -40 60 -20"
        stroke={wire}
        strokeWidth="7"
        fill="none"
        strokeDasharray={on ? "18 12" : undefined}
        strokeDashoffset={on ? -frame * 3 : 0}
      />
    </>
  );
};

const Dewar: Drawing = ({ state, frame }) => {
  const cold = state === "cold";
  return (
    <>
      <rect x="-90" y="-330" width="180" height="330" rx="36" fill={C.steel} />
      <rect x="-34" y="-370" width="68" height="50" rx="8" fill={C.steelDark} />
      <rect x="-90" y="-200" width="180" height="40" fill={cold ? C.ice : C.soft} opacity="0.9" />
      {cold && <path d="M-90 -40 L-60 -60 L-30 -40 L0 -60 L30 -40 L60 -60 L90 -40 L90 -10 L-90 -10 Z" fill={C.ice} />}
      {cold &&
        [0, 1, 2].map((n) => {
          const rise = (frame * 1.5 + n * 30) % 90;
          return <circle key={n} cx={(n - 1) * 26 + wave(frame + n * 20, 10, 8)} cy={-380 - rise} r={18 + rise / 6} fill={C.panel} opacity={1 - rise / 90} />;
        })}
    </>
  );
};

const PowerSupply: Drawing = ({ state, frame }) => {
  const on = state === "on";
  return (
    <>
      <rect x="-130" y="-190" width="260" height="190" rx="16" fill={C.steelDark} />
      <rect x="-104" y="-164" width="140" height="80" rx="8" fill={on ? "#173226" : "#2b2b2b"} />
      {on && <path d={`M-94 -124 ${[0, 1, 2, 3, 4, 5].map((n) => `L${-84 + n * 20} ${-124 + (n % 2 ? -1 : 1) * (16 + wave(frame + n * 9, 4, 6))}`).join(" ")}`} stroke={C.green} strokeWidth="5" fill="none" />}
      <circle cx="84" cy="-124" r="20" fill={on ? C.green : "#2b2b2b"} />
      <rect x="-104" y="-60" width="60" height="34" rx="10" fill={C.panel} transform={on ? undefined : "rotate(180 -74 -43)"} />
      <rect x="-104" y="-60" width="30" height="34" rx="10" fill={on ? C.green : C.red} />
    </>
  );
};

const Gauge: Drawing = ({ state, frame }) => {
  const angle = state === "high" ? 55 + wave(frame, 3, 3) : -55;
  return (
    <>
      <Stand y={-110} />
      <circle cy="-230" r="120" fill={C.panel} stroke={C.steelDark} strokeWidth="12" />
      <path d="M-80 -230 A80 80 0 0 1 80 -230" stroke={C.green} strokeWidth="14" fill="none" />
      <path d="M40 -299 A80 80 0 0 1 80 -230" stroke={C.red} strokeWidth="14" fill="none" />
      <line x1="0" y1="-230" x2="0" y2="-320" stroke={C.ink} strokeWidth="10" strokeLinecap="round" transform={`rotate(${angle} 0 -230)`} />
      <circle cy="-230" r="16" fill={C.ink} />
    </>
  );
};

const Flask: Drawing = ({ state, frame }) => (
  <>
    <path d="M-30 -330 L30 -330 L30 -210 L120 -20 Q125 0 100 0 L-100 0 Q-125 0 -120 -20 L-30 -210 Z" fill={C.glass} stroke={C.steel} strokeWidth="6" />
    {state === "full" && <path d="M-75 -110 L75 -110 L117 -22 Q120 -6 100 -6 L-100 -6 Q-120 -6 -117 -22 Z" fill={C.water} opacity="0.85" />}
    {state === "full" &&
      [0, 1, 2].map((n) => {
        const rise = (frame * 2 + n * 25) % 80;
        return <circle key={n} cx={(n - 1) * 40} cy={-30 - rise} r="10" fill={C.panel} opacity={1 - rise / 80} />;
      })}
    <rect x="-44" y="-350" width="88" height="24" rx="10" fill={C.steel} />
  </>
);

// The clinic: health, medicine and the body.
const HeartMonitor: Drawing = ({ state, frame }) => {
  const alarm = state === "alarm";
  const trace = alarm ? "M-130 -230 L-60 -230 L-40 -300 L-20 -160 L0 -310 L20 -150 L40 -290 L60 -230 L130 -230" : "M-130 -230 L-40 -230 L-20 -290 L0 -180 L20 -230 L130 -230";
  return (
    <>
      <Stand y={-130} />
      <rect x="-150" y="-350" width="300" height="230" rx="18" fill="#2b3a3a" />
      <path d={trace} stroke={alarm ? C.red : C.green} strokeWidth="7" fill="none" strokeLinejoin="round" />
      <circle cx={-130 + ((frame * 4) % 260)} cy="-230" r="9" fill={C.panel} />
      {alarm && <circle cx="120" cy="-370" r="18" fill={C.red} opacity={frame % 16 < 8 ? 1 : 0.3} />}
    </>
  );
};

const Thermometer: Drawing = ({ state, frame }) => {
  const level = state === "fever" ? 224 + wave(frame, 8, 8) : 110;
  return (
    <>
      <rect x="-24" y="-360" width="48" height="320" rx="24" fill={C.panel} stroke={C.ink} strokeWidth="5" />
      <rect x="-10" y={-60 - level} width="20" height={level + 20} rx="10" fill={C.red} />
      <circle cy="-46" r="42" fill={C.red} stroke={C.ink} strokeWidth="5" />
      {[0, 1, 2, 3, 4].map((n) => (
        <line key={n} x1="30" y1={-110 - n * 50} x2="56" y2={-110 - n * 50} stroke={C.ink} strokeWidth="5" />
      ))}
    </>
  );
};

const Pills: Drawing = ({ state, frame }) => (
  <g transform={state === "empty" ? `rotate(${wave(frame, 6, 4)} 0 0)` : undefined}>
    <rect x="-70" y="-220" width="140" height="220" rx="20" fill={C.amber} opacity="0.75" />
    <rect x="-78" y="-262" width="156" height="50" rx="10" fill={C.panel} stroke={C.ink} strokeWidth="4" />
    <rect x="-56" y="-196" width="112" height="64" rx="8" fill={C.panel} />
    <path d="M-20 -164 L20 -164 M0 -184 L0 -144" stroke={C.red} strokeWidth="8" strokeLinecap="round" />
    {state === "full" &&
      [0, 1, 2, 3, 4, 5].map((n) => <ellipse key={n} cx={-40 + (n % 3) * 40} cy={-30 - Math.floor(n / 3) * 34} rx="18" ry="11" fill={C.panel} />)}
  </g>
);

const Syringe: Drawing = ({ state, frame }) => (
  <g transform="rotate(-20 0 -100)">
    <rect x="-120" y="-130" width="200" height="60" rx="10" fill={C.panel} stroke={C.steel} strokeWidth="5" />
    {state === "full" && <rect x="-60" y="-122" width="136" height="44" rx="6" fill={C.leaf} opacity="0.8" />}
    <rect x={state === "full" ? -180 : -130} y="-112" width="70" height="24" fill={C.steelDark} />
    <rect x={state === "full" ? -200 : -150} y="-140" width="20" height="80" rx="6" fill={C.steelDark} />
    <line x1="80" y1="-100" x2="160" y2="-100" stroke={C.steelDark} strokeWidth="6" />
    {state === "full" && <circle cx="164" cy={-96 + ((frame * 2) % 60)} r="8" fill={C.leaf} opacity={1 - ((frame * 2) % 60) / 60} />}
    {[0, 1, 2].map((n) => (
      <line key={n} x1={-80 + n * 50} y1="-130" x2={-80 + n * 50} y2="-110" stroke={C.ink} strokeWidth="4" />
    ))}
  </g>
);

const Xray: Drawing = ({ state, frame }) => {
  const on = state === "on";
  return (
    <>
      <path d="M-100 -110 L-120 0 M100 -110 L120 0" stroke={C.steelDark} strokeWidth="12" strokeLinecap="round" />
      <rect x="-140" y="-370" width="280" height="260" rx="14" fill={on ? "#dff3f7" : "#3a4a4c"} stroke={C.steelDark} strokeWidth="8" />
      <g transform="rotate(-35 0 -240)" fill={on ? "#8aa9ae" : "#55686a"}>
        <rect x="-16" y="-330" width="32" height="180" rx="12" />
        <circle cx="-18" cy="-330" r="22" />
        <circle cx="18" cy="-330" r="22" />
        <circle cx="-18" cy="-150" r="22" />
        <circle cx="18" cy="-150" r="22" />
      </g>
      {on && <rect x="-130" y={-360 + ((frame * 4) % 240)} width="260" height="8" fill={C.water} opacity="0.5" />}
    </>
  );
};

// The classroom: education, concepts and history.
const Book: Drawing = ({ state, frame }) =>
  state === "open" ? (
    <>
      <path d="M0 -40 Q-70 -90 -150 -70 L-150 0 Q-70 -20 0 20 Q70 -20 150 0 L150 -70 Q70 -90 0 -40 Z" fill={C.accent} />
      <path d="M0 -50 Q-70 -110 -140 -90 L-140 -14 Q-70 -34 0 6 Q70 -34 140 -14 L140 -90 Q70 -110 0 -50 Z" fill={C.panel} />
      {[0, 1, 2].map((n) => (
        <path key={n} d={`M-120 ${-70 + n * 22} Q-70 ${-84 + n * 22} -20 ${-50 + n * 22} M20 ${-50 + n * 22} Q70 ${-84 + n * 22} 120 ${-70 + n * 22}`} stroke={C.ink} strokeWidth="4" fill="none" opacity="0.35" />
      ))}
      <path d="M0 -50 Q70 -110 140 -90 L140 -14 Q70 -34 0 6 Z" fill={C.panel} stroke={C.steel} strokeWidth="3" transform={`scale(${Math.cos(frame / 14)} 1)`} />
    </>
  ) : (
    <>
      <rect x="-120" y="-70" width="240" height="70" rx="8" fill={C.panel} />
      <rect x="-130" y="-90" width="250" height="30" rx="8" fill={C.accent} />
      <rect x="-130" y="-10" width="250" height="16" rx="6" fill={C.accent} />
      <rect x="-130" y="-90" width="26" height="96" rx="8" fill={C.brick} />
    </>
  );

const Globe: Drawing = ({ state, frame }) => {
  const turn = state === "spinning" ? Math.cos(frame / 12) : 0.5;
  return (
    <>
      <Stand y={-90} width={140} />
      <path d="M-120 -120 A130 130 0 0 0 60 -360" stroke={C.deskEdge} strokeWidth="10" fill="none" />
      <circle cy="-230" r="110" fill={C.water} />
      <ellipse cx={turn * 40} cy="-260" rx="40" ry="30" fill={C.leaf} />
      <ellipse cx={-turn * 50} cy="-190" rx="30" ry="40" fill={C.leaf} />
      <ellipse cy="-230" rx={Math.abs(turn) * 110} ry="110" fill="none" stroke={C.panel} strokeWidth="4" opacity="0.6" />
    </>
  );
};

const Lightbulb: Drawing = ({ state, frame }) => {
  const on = state === "on";
  return (
    <>
      {on &&
        [0, 1, 2, 3, 4, 5, 6, 7].map((n) => (
          <line key={n} x1="0" y1={-130 - 8 * wave(frame, 6)} x2="0" y2="-160" stroke={C.soft} strokeWidth="10" strokeLinecap="round" transform={`rotate(${n * 45} 0 -250)`} />
        ))}
      <circle cy="-250" r="90" fill={on ? "#f9e08a" : "#e8e2d4"} stroke={C.ink} strokeWidth="5" />
      <path d="M-20 -200 L0 -240 L20 -200" stroke={on ? C.amber : C.steel} strokeWidth="6" fill="none" />
      <rect x="-44" y="-160" width="88" height="70" rx="10" fill={C.steel} />
      <rect x="-60" y="-90" width="120" height="90" rx="12" fill={C.laptop} />
    </>
  );
};

const Scroll: Drawing = ({ state, frame }) =>
  state === "open" ? (
    <>
      <rect x="-110" y="-340" width="220" height="300" fill="#f3dfb3" />
      <rect x="-130" y="-370" width="260" height="40" rx="20" fill="#d9b77a" />
      <rect x="-130" y={-50 + wave(frame, 10, 6)} width="260" height="40" rx="20" fill="#d9b77a" />
      {[0, 1, 2, 3, 4].map((n) => (
        <rect key={n} x="-80" y={-300 + n * 48} width={n === 4 ? 90 : 160} height="12" rx="6" fill={C.ink} opacity="0.4" />
      ))}
    </>
  ) : (
    <>
      <rect x="-130" y="-80" width="260" height="80" rx="40" fill="#f3dfb3" />
      <ellipse cx="130" cy="-40" rx="20" ry="40" fill="#d9b77a" />
      <rect x="-20" y="-82" width="40" height="84" fill={C.red} opacity="0.8" />
    </>
  );

const Hourglass: Drawing = ({ state, frame }) => {
  const start = state === "start";
  return (
    <>
      <rect x="-110" y="-360" width="220" height="24" rx="8" fill={C.deskEdge} />
      <rect x="-110" y="-24" width="220" height="24" rx="8" fill={C.deskEdge} />
      <path d="M-90 -336 L90 -336 L10 -180 L90 -24 L-90 -24 L-10 -180 Z" fill={C.glass} stroke={C.steel} strokeWidth="5" />
      <path d={start ? "M-80 -326 L80 -326 L14 -196 L-14 -196 Z" : "M-8 -190 L8 -190 L4 -186 L-4 -186 Z"} fill={C.soft} />
      <path d={start ? "M-30 -24 L30 -24 L0 -60 Z" : "M-80 -24 L80 -24 L20 -130 L-20 -130 Z"} fill={C.soft} />
      {start && <line x1="0" y1="-190" x2="0" y2="-60" stroke={C.soft} strokeWidth="5" strokeDasharray="10 8" strokeDashoffset={-frame * 2} />}
    </>
  );
};

// The site, outdoors: nature, construction, agriculture and energy.
const Tree: Drawing = ({ state, frame }) => (
  <>
    <path d="M-22 0 L-14 -190 L14 -190 L22 0 Z" fill="#8b5a2b" />
    {state === "leafy" ? (
      <g transform={`rotate(${wave(frame, 30, 1.5)} 0 -190)`} fill={C.leaf}>
        <circle cy="-280" r="90" />
        <circle cx="-80" cy="-220" r="70" />
        <circle cx="80" cy="-220" r="70" />
      </g>
    ) : (
      <path d="M0 -180 L-70 -300 M0 -200 L60 -320 M-40 -250 L-100 -260 M30 -260 L100 -250" stroke="#8b5a2b" strokeWidth="12" strokeLinecap="round" />
    )}
  </>
);

const WindTurbine: Drawing = ({ state, frame }) => (
  <>
    <path d="M-14 0 L-6 -270 L6 -270 L14 0 Z" fill={C.panel} stroke={C.steel} strokeWidth="3" />
    <g transform={`rotate(${state === "spinning" ? frame * 6 : 20} 0 -270)`}>
      {[0, 120, 240].map((angle) => (
        <path key={angle} d="M0 -270 Q16 -320 0 -380 Q-12 -320 0 -270 Z" fill={C.panel} stroke={C.steel} strokeWidth="3" transform={`rotate(${angle} 0 -270)`} />
      ))}
    </g>
    <circle cy="-270" r="14" fill={C.steelDark} />
  </>
);

const SolarPanel: Drawing = ({ state, frame }) => {
  const charging = state === "charging";
  return (
    <>
      <path d="M-60 -110 L-70 0 M60 -150 L70 0" stroke={C.steelDark} strokeWidth="12" />
      <path d="M-140 -90 L140 -170 L120 -280 L-150 -200 Z" fill={charging ? "#2f5d8a" : "#4a5a6a"} stroke={C.panel} strokeWidth="5" />
      <path d="M-147 -145 L130 -225 M-50 -116 L-70 -225 M45 -144 L28 -255" stroke={C.panel} strokeWidth="4" />
      {charging && (
        <g transform="translate(110 -320)">
          <circle r={36 + wave(frame, 6, 4)} fill={C.soft} opacity="0.5" />
          <path d="M6 -26 L-14 4 L2 4 L-6 26 L14 -6 L-2 -6 Z" fill={C.amber} />
        </g>
      )}
    </>
  );
};

const Bricks: Drawing = ({ state, frame }) => {
  const rows = state === "built" ? 6 : 3;
  return (
    <>
      {Array.from({ length: rows }, (_, row) =>
        [0, 1, 2].map((n) => (
          <rect key={`${row}-${n}`} x={-140 + n * 96 + (row % 2) * 24} y={-54 - row * 54} width="88" height="48" rx="4" fill={C.brick} />
        )),
      )}
      {state === "half" && <rect x="-44" y={-260 + Math.abs(wave(frame, 12, 60))} width="88" height="48" rx="4" fill={C.brick} opacity="0.8" />}
    </>
  );
};

const Sprout: Drawing = ({ state, frame }) => (
  <>
    <ellipse cy="-10" rx="130" ry="36" fill="#7d5534" />
    {state === "grown" ? (
      <g transform={`rotate(${wave(frame, 25, 3)} 0 -20)`}>
        <path d="M0 -20 L0 -280" stroke={C.leaf} strokeWidth="12" strokeLinecap="round" />
        <path d="M0 -120 Q-90 -150 -100 -220 Q-30 -200 0 -140 M0 -170 Q90 -200 100 -270 Q30 -250 0 -190" fill={C.leaf} />
        <ellipse cy="-300" rx="22" ry="44" fill={C.amber} />
      </g>
    ) : (
      <ellipse cy="-40" rx="22" ry="14" fill="#c9955c" />
    )}
  </>
);

// The generic room: anything.
const Box: Drawing = ({ state, frame }) => (
  <>
    <rect x="-120" y="-190" width="240" height="190" rx="6" fill="#c9955c" />
    {state === "open" ? (
      <path d={`M-120 -190 L-170 ${-260 + wave(frame, 5, 10)} L-60 -240 L-10 -190 Z M120 -190 L170 ${-260 - wave(frame, 5, 10)} L60 -240 L10 -190 Z`} fill="#b07d48" />
    ) : (
      <rect x="-24" y="-190" width="48" height="120" fill="#e8d2a6" />
    )}
  </>
);

const Lamp: Drawing = ({ state, frame }) => (
  <>
    {state === "on" && <path d="M-60 -260 L60 -260 L180 0 L-180 0 Z" fill={C.soft} opacity={0.22 + wave(frame, 8, 0.04)} />}
    <rect x="-80" y="-20" width="160" height="20" rx="10" fill={C.laptop} />
    <rect x="-8" y="-260" width="16" height="240" fill={C.laptop} />
    <path d="M-110 -250 L110 -250 L70 -360 L-70 -360 Z" fill={state === "on" ? "#f9e08a" : C.deskEdge} />
  </>
);

const Clock: Drawing = ({ state, frame }) => {
  const [hour, minute] = state === "late" ? [345, 330] : [240, 0];
  return (
    <>
      <path d="M-50 -100 L-80 0 M50 -100 L80 0" stroke={C.laptop} strokeWidth="12" strokeLinecap="round" />
      <circle cy="-220" r="130" fill={C.panel} stroke={state === "late" ? C.red : C.ink} strokeWidth="12" />
      {[0, 90, 180, 270].map((angle) => (
        <line key={angle} x1="0" y1="-330" x2="0" y2="-310" stroke={C.ink} strokeWidth="8" transform={`rotate(${angle} 0 -220)`} />
      ))}
      <line x1="0" y1="-220" x2="0" y2="-290" stroke={C.ink} strokeWidth="12" strokeLinecap="round" transform={`rotate(${hour} 0 -220)`} />
      <line x1="0" y1="-220" x2="0" y2="-320" stroke={C.ink} strokeWidth="8" strokeLinecap="round" transform={`rotate(${minute} 0 -220)`} />
      <line x1="0" y1="-220" x2="0" y2="-325" stroke={C.red} strokeWidth="4" transform={`rotate(${frame * 6} 0 -220)`} />
      <circle cy="-220" r="12" fill={C.ink} />
    </>
  );
};

const Scale: Drawing = ({ state, frame }) => {
  const tilt = state === "tipped" ? 14 + wave(frame, 10, 1) : wave(frame, 16, 1);
  const pan = (x: number) => (
    <g transform={`rotate(${-tilt} ${x} -300)`}>
      <path d={`M${x} -300 L${x - 60} -180 M${x} -300 L${x + 60} -180`} stroke={C.steelDark} strokeWidth="4" />
      <path d={`M${x - 75} -180 L${x + 75} -180 Q${x} -130 ${x - 75} -180 Z`} fill={C.amber} />
    </g>
  );
  return (
    <>
      <rect x="-80" y="-24" width="160" height="24" rx="10" fill={C.laptop} />
      <rect x="-10" y="-320" width="20" height="300" fill={C.laptop} />
      <g transform={`rotate(${tilt} 0 -310)`}>
        <rect x="-130" y="-318" width="260" height="16" rx="8" fill={C.laptop} />
        {pan(-120)}
        {pan(120)}
      </g>
    </>
  );
};

const Sign: Drawing = ({ state, frame }) => (
  <g transform={`rotate(${wave(frame, 14, 3)} 0 0)`}>
    <rect x="-10" y="-160" width="20" height="160" fill={C.deskEdge} />
    <rect x="-120" y="-370" width="240" height="220" rx="20" fill={state === "failed" ? C.red : C.green} />
    <g transform="translate(0 -260)">{state === "failed" ? <Cross size={50} /> : <Check size={60} />}</g>
  </g>
);

// Each drawing with how tall it stands at most, so its label sits just above it.
const DRAWINGS = new Map<string, { Drawn: Drawing; top: number }>([
  ["computer", { Drawn: Computer, top: 320 }],
  ["papers", { Drawn: Papers, top: 260 }],
  ["chart", { Drawn: Chart, top: 360 }],
  ["phone", { Drawn: Phone, top: 210 }],
  ["server", { Drawn: Server, top: 370 }],
  ["coil", { Drawn: Coil, top: 200 }],
  ["dewar", { Drawn: Dewar, top: 440 }],
  ["power_supply", { Drawn: PowerSupply, top: 190 }],
  ["gauge", { Drawn: Gauge, top: 350 }],
  ["flask", { Drawn: Flask, top: 350 }],
  ["heart_monitor", { Drawn: HeartMonitor, top: 390 }],
  ["thermometer", { Drawn: Thermometer, top: 360 }],
  ["pills", { Drawn: Pills, top: 262 }],
  ["syringe", { Drawn: Syringe, top: 190 }],
  ["xray", { Drawn: Xray, top: 370 }],
  ["book", { Drawn: Book, top: 100 }],
  ["globe", { Drawn: Globe, top: 360 }],
  ["lightbulb", { Drawn: Lightbulb, top: 360 }],
  ["scroll", { Drawn: Scroll, top: 370 }],
  ["hourglass", { Drawn: Hourglass, top: 360 }],
  ["tree", { Drawn: Tree, top: 370 }],
  ["wind_turbine", { Drawn: WindTurbine, top: 380 }],
  ["solar_panel", { Drawn: SolarPanel, top: 350 }],
  ["bricks", { Drawn: Bricks, top: 330 }],
  ["sprout", { Drawn: Sprout, top: 340 }],
  ["box", { Drawn: Box, top: 260 }],
  ["lamp", { Drawn: Lamp, top: 360 }],
  ["clock", { Drawn: Clock, top: 350 }],
  ["scale", { Drawn: Scale, top: 320 }],
  ["sign", { Drawn: Sign, top: 370 }],
]);

// Each prop draws its consequence states from consequences.tsx, and its first two itself.
const DRAWN = new Map(
  [...DRAWINGS].map(([id, { Drawn, top }]) => {
    const WithConsequences: Drawing = ({ state, frame }) => {
      const Then = CONSEQUENCES.get(`${id}:${state}`);
      return Then ? <Then frame={frame} Base={Drawn} /> : <Drawn state={state} frame={frame} />;
    };
    return [id, { Drawn: WithConsequences, top }];
  }),
);

/** A catalog prop's drawing, or nothing for a name the catalog does not draw. */
export const drawingOf = (id: string) => DRAWN.get(id);
