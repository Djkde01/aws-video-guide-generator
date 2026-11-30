import { interpolate } from "remotion";
import { layoutOf, type Box, type Layer, type Slot } from "./backdrops";
import { CardView } from "./cards";
import { poseOf, propsOf, settingOf } from "./catalog";
import { outfitOf, Person, type Pose } from "./figures";
import { MapView } from "./maps";
import type { ComposedLayout, ComposedPanel, ComposedShot } from "./props";
import { driftOf, PropView } from "./stage";
import { COLORS, entered, FADE_FRAMES, FONT, SCENE_COLORS as C } from "./theme";

// A composed scene: one pulse is one scene. The setting's backdrop fills the frame, a figure and props
// stand where the layout leaves the backdrop free, and one to three panels hold the slides. The panel
// boxes are the owner's sketches (tmp/9.png to tmp/16.png) scaled from about 1165x690 to 1920x1080.
// stand is where the figure and props stand: from..to across the frame, the figure at x, scaled so its
// head (top) stays below a panel above it; null when no free room is wide enough for a figure.
type Stand = { from: number; to: number; x: number; scale: number; top: number };
const FIGURE_HEIGHT = 660;
const FLOOR = 1000;
const standing = (from: number, to: number, x: number, scale = 1): Stand => ({ from, to, x, scale, top: FLOOR - FIGURE_HEIGHT * scale });

const LEFT = { x: 90, y: 120, width: 770, height: 820 };
const RIGHT = { x: 1060, y: 120, width: 770, height: 820 };
const BOTTOM_BAND = { x: 90, y: 570, width: 1740, height: 360 };
// Two or three panels side by side use the frame's width: a small outer margin and a narrow gap, so
// the cards inside draw larger than the sketches' proportions would allow.
const OUTER = 40;
const columns = (count: number, gap: number) => {
  const width = Math.floor((1920 - 2 * OUTER - (count - 1) * gap) / count);
  return Array.from({ length: count }, (_, n) => ({ x: OUTER + n * (width + gap), y: 80, width, height: 920 }));
};

export const LAYOUTS: Record<ComposedLayout, { boxes: Box[]; stand: Stand | null }> = {
  // ponytail: the figure shrinks to 0.75 under the top band; a stage that knows the free region would replace this.
  "band-top": { boxes: [{ x: OUTER, y: 60, width: 1920 - 2 * OUTER, height: 420 }], stand: standing(0, 1920, 1010, 0.75) },
  "band-bottom": { boxes: [BOTTOM_BAND], stand: null },
  "panel-left": { boxes: [LEFT], stand: standing(900, 1920, 1070) },
  "panel-right": { boxes: [RIGHT], stand: standing(0, 1020, 780) },
  "columns-2": { boxes: columns(2, 32), stand: null },
  full: { boxes: [{ x: 90, y: 170, width: 1740, height: 760 }], stand: null },
  "bands-2": {
    boxes: [
      { x: OUTER, y: 60, width: 1920 - 2 * OUTER, height: 440 },
      { x: OUTER, y: 530, width: 1920 - 2 * OUTER, height: 470 },
    ],
    stand: null,
  },
  "columns-3": { boxes: columns(3, 28), stand: null },
};

// A panel comes into focus over this many frames, and is dimmed to this opacity before.
const FOCUS = 15;
const DIM = 0.45;
const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

/** The slide a panel shows: its template and content, or its map. */
const slideOf = (panel: ComposedPanel) => JSON.stringify("card" in panel ? panel.card : { map: panel.map, caption: panel.caption });

/** The panels a layout shows: no slide twice in one scene (a repeat is dropped, the first kept), at most its boxes. */
export const panelsOf = (panels: ComposedPanel[], boxes: number) =>
  panels.filter((panel, n) => panels.findIndex((other) => slideOf(other) === slideOf(panel)) === n).slice(0, boxes);

/** When each panel comes into focus: as given, or spread from the end of the fade to 70 % of the shot. One alone is lit from the start. */
export const focusTimes = (given: (number | undefined)[], frames: number) =>
  given.map((at, n) =>
    at ?? (given.length === 1 ? -FOCUS : Math.round(FADE_FRAMES + (n * (frames * 0.7 - FADE_FRAMES)) / (given.length - 1))),
  );

/** How lit a panel focused at `at` is at this frame: 0 dimmed, 1 in focus, and it stays lit. */
export const litAt = (frame: number, at: number) => interpolate(frame, [at, at + FOCUS], [0, 1], clamp);

const smooth = (t: number) => t * t * (3 - 2 * t);

/** The setting's backdrop, drifting as a staged scene does, with the figure and props in the free room. */
const Backdrop = ({ shot, frame, fps }: { shot: ComposedShot; frame: number; fps: number }) => {
  const setting = settingOf(shot.setting);
  const layout = layoutOf(setting.id);
  const stand = LAYOUTS[shot.layout].stand;
  const scene = stand ? shot.scene : null;
  // Each prop takes the first free place of its kind inside the free room; one with no place is left out.
  const taken = new Set<Slot>();
  const placed = (scene ? propsOf(setting, scene.props) : []).flatMap((prop) => {
    const slot = layout.slots.find((s) => !taken.has(s) && s.holds.includes(prop.placement) && s.x - 140 * s.scale >= stand!.from && s.x + 140 * s.scale <= stand!.to);
    if (!slot) return [];
    taken.add(slot);
    return [{ prop, slot }];
  });
  const shift = (layer: Layer) => `translate(${(driftOf(layer) * (1 - 2 * smooth(Math.min(1, frame / shot.frames)))).toFixed(2)} 0)`;
  const inLayer = (layer: Layer) =>
    placed.map(({ prop, slot }, n) =>
      slot.layer === layer ? <PropView key={prop.id} prop={prop} slot={slot} enter={entered(frame, FADE_FRAMES + n * 8, fps, 12)} changeAt={0} focus={n === 0} frame={frame} /> : null,
    );
  const facing = placed.length && placed[0].slot.x < stand!.x ? -1 : 1;
  return (
    <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{ position: "absolute", left: 0, top: 0 }}>
      <g transform={shift("back")}>
        <layout.Back frame={frame} />
        {inLayer("back")}
      </g>
      <g transform={shift("mid")}>
        <layout.Mid frame={frame} />
        {inLayer("mid")}
        {scene && stand && (
          <g data-figure transform={`translate(${stand.x} ${FLOOR}) scale(${stand.scale})`}>
            <Person who={scene.protagonist} mood={scene.mood} pose={poseOf(scene.pose, scene.mood) as Pose} outfit={outfitOf(setting.id)} frame={frame} facing={facing} />
          </g>
        )}
      </g>
      <g transform={shift("front")}>{inLayer("front")}</g>
    </svg>
  );
};

// A card is fit as if it were about CARD.width x CARD.height (most cards' full-frame size), at least
// MIN_SCALE so its text stays readable (body text 50 px becomes 28 px), never wider than CARD.width,
// centred in a box of the panel's shape.
const CARD = { width: 1500, height: 620 };
export const MIN_SCALE = 0.56;
const MAX_SCALE = 0.8;
const PAD = 40;

/** The share of its full-frame size a card is drawn at in this box. */
export const cardScale = (box: Box) => Math.min(MAX_SCALE, Math.max(MIN_SCALE, Math.min(box.width / CARD.width, box.height / CARD.height)));

/** One slide inside its panel box, at a contained scale. Alone it reveals by parts; with others it appears at once. */
const Slide = ({ panel, box, alone, frame, fps }: { panel: ComposedPanel; box: Box; alone: boolean; frame: number; fps: number }) => {
  const reveals = alone ? panel.reveals : panel.reveals.map(() => 0);
  if ("card" in panel) {
    const scale = cardScale(box);
    const width = box.width / scale;
    const height = box.height / scale;
    return (
      <div style={{ position: "absolute", width, height, transform: `scale(${scale})`, transformOrigin: "0 0", display: "flex", alignItems: "center", justifyContent: "center", overflowWrap: "break-word" }}>
        <CardView card={panel.card} reveals={reveals} frame={frame} fps={fps} width={Math.min(CARD.width, width - 2 * PAD)} />
      </div>
    );
  }
  // A map keeps the frame's layout: as wide as the panel, cut to the panel's shape around the frame's middle.
  const scale = box.width / 1920;
  const height = box.height / scale;
  const shot = { kind: "map" as const, from: 0, frames: 0, map: panel.map, caption: panel.caption, layout: panel.layout, reveals, highlights: alone ? panel.highlights : [] };
  return (
    <div style={{ position: "absolute", width: 1920, height, transform: `scale(${scale})`, transformOrigin: "0 0", overflow: "hidden" }}>
      <div style={{ position: "absolute", top: (height - 1080) / 2 }}>
        <MapView shot={shot} frame={frame} fps={fps} />
      </div>
    </div>
  );
};

/** A full frame: the backdrop, then each panel, dimmed and gray until its focus, then lit for good. */
export const ComposedView = ({ shot, frame, fps }: { shot: ComposedShot; frame: number; fps: number }) => {
  const { boxes } = LAYOUTS[shot.layout];
  const panels = panelsOf(shot.panels, boxes.length);
  const focus = focusTimes(panels.map((panel) => panel.focusAt), shot.frames);
  return (
    <div data-composed={shot.layout} style={{ position: "relative", width: 1920, height: 1080, overflow: "hidden", fontFamily: FONT, color: COLORS.text, background: C.wall }}>
      <Backdrop shot={shot} frame={frame} fps={fps} />
      {panels.map((panel, n) => {
        const box = boxes[n];
        const lit = litAt(frame, focus[n]);
        return (
          <div
            key={n}
            data-panel={n}
            data-lit={lit.toFixed(2)}
            style={{
              position: "absolute",
              left: box.x,
              top: box.y,
              width: box.width,
              height: box.height,
              borderRadius: 36,
              overflow: "hidden",
              background: "rgba(255, 255, 255, 0.9)",
              boxShadow: "0 14px 40px rgba(60, 40, 20, 0.22)",
              opacity: DIM + (1 - DIM) * lit,
              filter: `grayscale(${(1 - lit).toFixed(3)})`,
              transform: `scale(${0.97 + 0.03 * lit})`,
            }}
          >
            <Slide panel={panel} box={box} alone={panels.length === 1} frame={frame} fps={fps} />
          </div>
        );
      })}
    </div>
  );
};
