import { interpolate, interpolateColors } from "remotion";
import type { MapLayout, MapShot, Visual } from "./props";
import { COLORS, entered } from "./theme";

// Presentational: a map draws from the frame it is given, so tests render it at any frame.
type Props = { shot: MapShot; frame: number; fps: number };

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
// The colors of the PNG maps (pipeline/src/video_guide/maps.py).
const INK = "#000000";
const CELL = "#fff9ee";
const MARKED_CELL = "#f2c48d";
// A part fades in over this many frames from its reveal, the frame its PNG stage showed from.
const FADE = 12;
// An edge starts to draw once both its nodes are in, and draws over EDGE_DRAW frames.
const EDGE_DELAY = 6;
const EDGE_DRAW = 15;
// A marked part lights up over this many frames.
const LIGHT = 10;
// Text on steps and tables, and their caption, in pixels: readable from far away.
const STEP_SIZE = 36;
const TABLE_SIZE = 32;
const CAPTION_SIZE = 32;

const shownAt = (frame: number, at: number) => interpolate(frame, [at, at + FADE], [0, 1], clamp);

/** The part marked at this frame, and how far it has lit up, or none before the first mark. */
const markOf = (shot: MapShot, frame: number) => {
  const mark = shot.highlights.filter((entry) => entry.at <= frame).at(-1);
  return mark ? { part: mark.part, lit: interpolate(frame, [mark.at, mark.at + LIGHT], [0, 1], clamp) } : null;
};

const curve = (path: number[][]) =>
  path.map(([x, y], index) => `${index === 0 ? "M" : index % 3 === 1 ? "C" : ""}${x} ${y}`).join(" ");

const Graph = ({ shot, layout, frame, fps }: Props & { layout: MapLayout }) => {
  const mark = markOf(shot, frame);
  return (
    <svg width={1920} height={1080} viewBox="0 0 1920 1080">
      {layout.edges.map((edge, index) => {
        const start = Math.max(shot.reveals[edge.source], shot.reveals[edge.target]) + EDGE_DELAY;
        const drawn = interpolate(frame, [start, start + EDGE_DRAW], [0, 1], clamp);
        return (
          <g key={index}>
            <path data-edge={index} d={curve(edge.path)} fill="none" stroke={INK} strokeWidth={2} pathLength={1} strokeDasharray={1} strokeDashoffset={1 - drawn} />
            <polygon points={edge.arrow.map((point) => point.join(",")).join(" ")} fill={INK} opacity={interpolate(drawn, [0.8, 1], [0, 1], clamp)} />
          </g>
        );
      })}
      {layout.nodes.map((node, index) => {
        const at = shot.reveals[index];
        const grow = 0.85 + 0.15 * Math.min(1, entered(frame, at, fps));
        const lit = mark?.part === index ? mark.lit : 0;
        return (
          <g
            key={index}
            data-part={index}
            data-highlighted={mark?.part === index}
            style={{ opacity: shownAt(frame, at) }}
            transform={`translate(${node.x} ${node.y}) scale(${grow}) translate(${-node.x} ${-node.y})`}
          >
            <rect x={node.x - node.width / 2} y={node.y - node.height / 2} width={node.width} height={node.height} rx={Math.min(18, node.height / 4)}
              fill={interpolateColors(lit, [0, 1], [COLORS.accent, COLORS.highlight])} stroke={INK} strokeWidth={1.5} />
            {node.lines.map((line, row) => (
              <text key={row} x={line.x} y={line.y} fontSize={line.size} textAnchor="middle" fill={lit > 0.5 ? "white" : INK}>
                {line.text}
              </text>
            ))}
          </g>
        );
      })}
      {layout.caption.map((line, row) => (
        <text key={row} x={line.x} y={line.y} fontSize={line.size} textAnchor="middle" fill={COLORS.text}>
          {line.text}
        </text>
      ))}
    </svg>
  );
};

const Steps = ({ shot, frame, fps }: Props) => {
  const mark = markOf(shot, frame);
  return (
    <div style={{ display: "flex", alignItems: "center", justifyContent: "center", width: 1728 }}>
      {shot.map.nodes.map((node, index) => {
        const at = shot.reveals[index];
        const lit = mark?.part === index ? mark.lit : 0;
        const rise = 1 - Math.min(1, entered(frame, at, fps));
        return [
          index > 0 && (
            // The arrow into a step draws with the step, as the PNG showed them together.
            <svg key={`edge-${index}`} width={64} height={40} viewBox="0 0 64 40" style={{ flex: "0 0 64px" }}>
              <g data-edge={index - 1} style={{ transform: `scaleX(${interpolate(frame, [at, at + EDGE_DRAW], [0, 1], clamp)})` }}>
                <line x1={6} y1={20} x2={46} y2={20} stroke={COLORS.text} strokeWidth={5} />
                <polygon points="44,8 60,20 44,32" fill={COLORS.text} />
              </g>
            </svg>
          ),
          <div
            key={index}
            data-part={index}
            data-highlighted={mark?.part === index}
            style={{
              opacity: shownAt(frame, at),
              transform: `translateY(${rise * 40}px)`,
              flex: "1 1 0",
              maxWidth: 340,
              padding: "28px 20px",
              borderRadius: 24,
              border: `2px solid ${INK}`,
              background: interpolateColors(lit, [0, 1], [COLORS.accent, COLORS.highlight]),
              color: lit > 0.5 ? "white" : INK,
              textAlign: "center",
              overflowWrap: "anywhere",
            }}
          >
            <div style={{ fontSize: 48, fontWeight: 700 }}>{index + 1}</div>
            <div style={{ fontSize: STEP_SIZE, lineHeight: 1.2 }}>{node.label}</div>
          </div>,
        ];
      })}
    </div>
  );
};

const Table = ({ shot, frame }: Props) => {
  const mark = markOf(shot, frame);
  const cell = { border: `1.5px solid ${INK}`, padding: "14px 22px", fontSize: TABLE_SIZE, lineHeight: 1.25, textAlign: "left" } as const;
  return (
    <table style={{ borderCollapse: "collapse", maxWidth: 1728, background: CELL, color: INK }}>
      <thead>
        <tr>
          {shot.map.columns.map((column, index) => (
            <th key={index} style={{ ...cell, background: COLORS.accent, fontWeight: 700 }}>
              {column}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {shot.map.rows.map((row, index) => {
          const shown = shownAt(frame, shot.reveals[index]);
          const lit = mark?.part === index ? mark.lit : 0;
          return (
            <tr
              key={index}
              data-part={index}
              data-highlighted={mark?.part === index}
              style={{ opacity: shown, transform: `translateY(${(1 - shown) * 24}px)`, background: interpolateColors(lit, [0, 1], [CELL, MARKED_CELL]) }}
            >
              {row.cells.map((text, column) => (
                <td key={column} style={cell}>
                  {text}
                </td>
              ))}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
};

const LAYOUTS: Record<Exclude<Visual["kind"], "graph">, typeof Steps> = { steps: Steps, table: Table };

export const MapView = (props: Props) => {
  const { shot } = props;
  if (shot.layout) return <Graph {...props} layout={shot.layout} />;
  if (shot.map.kind === "graph") throw new Error("A graph needs the layout the pipeline computed");
  const Layout = LAYOUTS[shot.map.kind];
  return (
    <div style={{ width: 1920, height: 1080, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 64 }}>
      <Layout {...props} />
      {shot.caption.trim() && (
        <div style={{ fontSize: CAPTION_SIZE, color: COLORS.text, maxWidth: 1500, textAlign: "center" }}>“{shot.caption.trim()}”</div>
      )}
    </div>
  );
};
