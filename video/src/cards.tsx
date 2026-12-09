import type { CSSProperties, ReactNode } from "react";
import { Easing, interpolate } from "remotion";
import type { Card } from "./props";
import { COLORS, entered } from "./theme";

// Presentational: every card draws from the frame it is given, so tests render it at any frame.
// width fits a card into a narrower box than the frame (a composed scene's panel); none keeps its own.
type Props = { card: Card; reveals: number[]; frame: number; fps: number; width?: number };

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
// The title's accent bar draws this many frames after the title starts to enter.
const TITLE_BAR_DELAY = 8;
// The first section enters just after its card's title, not with it.
const FIRST_SECTION_DELAY = 6;
// A statement shows one more word every this many frames, each fading in over WORD_FADE frames.
const WORD_STAGGER = 3;
const WORD_FADE = 10;
// The underline sweeps across this many frames once the last word is in.
const UNDERLINE_SWEEP = 18;

/**
 * One revealed part. Tests find it by data-part and read its opacity.
 * It rises into place; a caller that passes its own `transform` replaces that motion.
 */
const Part = ({ index, progress, style, children }: {
  index: number; progress: number; style?: CSSProperties; children: ReactNode;
}) => (
  <div data-part={index} style={{ opacity: progress, transform: `translateY(${(1 - progress) * 40}px)`, ...style }}>
    {children}
  </div>
);

const Title = ({ text, progress, frame, at, fps }: { text: string; progress: number; frame: number; at: number; fps: number }) => {
  const bar = entered(frame, at + TITLE_BAR_DELAY, fps, 30);
  if (!text) return null;
  return (
    <>
      <div style={{ fontSize: 96, fontWeight: 700, lineHeight: 1.05, opacity: progress }}>{text}</div>
      <div style={{ height: 10, width: 220 * bar, background: COLORS.cardAccent, borderRadius: 5, margin: "28px 0 32px" }} />
    </>
  );
};

const Hierarchy = ({ card, reveals, frame, fps, width = 1300 }: Props) => {
  const first = entered(frame, reveals[0], fps);
  return (
    <div style={{ width }}>
      <Part index={0} progress={first}>
        <Title text={card.title} progress={1} frame={frame} at={reveals[0]} fps={fps} />
        {card.subtitle && (
          <div style={{ fontSize: 56, fontWeight: 700, color: COLORS.cardAccent, marginBottom: 20 }}>{card.subtitle}</div>
        )}
        {card.text && <div style={{ fontSize: 50, lineHeight: 1.3, marginBottom: 36 }}>{card.text}</div>}
      </Part>
      {card.bullets.map((bullet, index) => {
        const progress = entered(frame, reveals[index + 1], fps, 14);
        return (
          <Part key={index} index={index + 1} progress={progress} style={{ transform: `translateX(${(1 - progress) * -60}px)` }}>
            <div style={{ display: "flex", alignItems: "center", gap: 28, marginBottom: 22 }}>
              <div
                style={{
                  flex: "0 0 26px",
                  height: 26,
                  borderRadius: 8,
                  background: COLORS.cardAccent,
                  transform: `scale(${progress}) rotate(${(1 - progress) * 90}deg)`,
                }}
              />
              <div style={{ fontSize: 54, fontWeight: 700 }}>{bullet}</div>
            </div>
          </Part>
        );
      })}
    </div>
  );
};

const Sections = ({ card, reveals, frame, fps, width = 1400 }: Props) => {
  // The newest section stands out; the ones before it step back.
  const current = reveals.filter((at) => at <= frame).length - 1;
  return (
    <div style={{ width }}>
      <Title text={card.title} progress={entered(frame, reveals[0], fps)} frame={frame} at={reveals[0]} fps={fps} />
      {card.sections.map((section, index) => (
        <Part key={index} index={index} progress={entered(frame, reveals[index] + (index === 0 ? FIRST_SECTION_DELAY : 0), fps)}>
          <div style={{ display: "flex", gap: 36, marginBottom: 40, opacity: index < current ? 0.5 : 1 }}>
            <div
              style={{
                flex: "0 0 84px",
                height: 84,
                borderRadius: "50%",
                background: index === current ? COLORS.cardAccent : COLORS.accent,
                color: "white",
                fontSize: 46,
                fontWeight: 700,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              {index + 1}
            </div>
            <div>
              <div style={{ fontSize: 54, fontWeight: 700, color: COLORS.cardAccent }}>{section.heading}</div>
              <div style={{ fontSize: 44, lineHeight: 1.3, marginTop: 8 }}>{section.text}</div>
            </div>
          </div>
        </Part>
      ))}
    </div>
  );
};

const Statement = ({ card, reveals, frame, fps, width = 1500 }: Props) => {
  const words = card.text.split(/\s+/).filter(Boolean);
  const start = reveals[0];
  const sweep = interpolate(frame - start - words.length * WORD_STAGGER, [0, UNDERLINE_SWEEP], [0, 1], { ...clamp, easing: Easing.out(Easing.cubic) });
  return (
    <Part index={0} progress={entered(frame, start, fps, 30)} style={{ transform: "none" }}>
      <div style={{ width, textAlign: "center", fontSize: 92, fontWeight: 700, lineHeight: 1.2 }}>
        {words.map((word, index) => {
          const progress = interpolate(frame - start - index * WORD_STAGGER, [0, WORD_FADE], [0, 1], clamp);
          return (
            <span
              key={index}
              style={{ display: "inline-block", marginRight: 26, opacity: progress, transform: `translateY(${(1 - progress) * 24}px)` }}
            >
              {word}
            </span>
          );
        })}
        <div style={{ height: 12, width: 600 * sweep, margin: "36px auto 0", background: COLORS.cardAccent, borderRadius: 6 }} />
      </div>
    </Part>
  );
};

/**
 * A figure that counts up to its value when its digits are a plain integer, as "40 %".
 * A figure with separators or decimals, as "1.200" or "3,5", shows as written from the start.
 */
const Figure = ({ value, progress }: { value: string; progress: number }) => {
  const match = value.match(/^(\D*)(\d+)(\D*)$/);
  const shown = match && progress < 1 ? `${match[1]}${Math.round(Number(match[2]) * progress)}${match[3]}` : value;
  return <div style={{ fontSize: 180, fontWeight: 700, color: COLORS.cardAccent, lineHeight: 1 }}>{shown}</div>;
};

const NumberCard = ({ card, reveals, frame, fps }: Props) => {
  const progress = entered(frame, reveals[0], fps, 30);
  const [entry] = card.numbers;
  return (
    <Part index={0} progress={progress} style={{ textAlign: "center" }}>
      <Figure value={entry.value} progress={progress} />
      <div style={{ fontSize: 60, fontWeight: 700, marginTop: 24 }}>{entry.label}</div>
    </Part>
  );
};

const Comparison = ({ card, reveals, frame, fps, width }: Props) => (
  // In a box narrower than both figures side by side, they stack.
  <div style={{ display: "flex", gap: 120, alignItems: "center", ...(width && { width, flexWrap: "wrap", justifyContent: "center", rowGap: 60 }) }}>
    {card.numbers.map((entry, index) => {
      const progress = entered(frame, reveals[index], fps, 30);
      return (
        <Part key={index} index={index} progress={progress} style={{ textAlign: "center", width: Math.min(640, width ?? 640) }}>
          <Figure value={entry.value} progress={progress} />
          <div style={{ fontSize: 56, fontWeight: 700, marginTop: 24 }}>{entry.label}</div>
        </Part>
      );
    })}
  </div>
);

const Quote = ({ card, reveals, frame, fps, width = 1400 }: Props) => {
  const progress = entered(frame, reveals[0], fps, 30);
  return (
    <Part index={0} progress={progress} style={{ width }}>
      <div style={{ fontSize: 240, lineHeight: 0.6, color: COLORS.accent, fontWeight: 700 }}>“</div>
      <div style={{ fontSize: 68, lineHeight: 1.3, fontWeight: 700 }}>{card.text}</div>
      <div style={{ fontSize: 44, color: COLORS.cardAccent, marginTop: 36, textAlign: "right" }}>{`~ ${card.source}`}</div>
    </Part>
  );
};

const TEMPLATES = {
  statement: Statement,
  hierarchy: Hierarchy,
  sections: Sections,
  number: NumberCard,
  comparison: Comparison,
  quote: Quote,
};

export const CardView = (props: Props) => {
  const Template = TEMPLATES[props.card.template];
  return <Template {...props} />;
};
