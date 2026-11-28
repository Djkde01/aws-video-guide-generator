import { Easing, interpolate } from "remotion";
import { layoutOf, type Box, type Layer, type Slot } from "./backdrops";
import { poseOf, propsOf, settingOf, type CatalogSetting, type PlacedProp } from "./catalog";
import { drawingOf } from "./drawings";
import { outfitOf, Person, reachOf, Robot, type Outfit, type Pose } from "./figures";
import type { Mood, Scene } from "./props";
import { entered, FONT, SCENE_COLORS as C } from "./theme";

// A scene staged in its setting. The setting never changes size or place: the camera only drifts
// sideways, the back layer least and the front most, and never zooms. What changes from one scene to
// the next happens inside it: the props come in one after another from what holds them, the figure
// walks to the prop the scene is about and takes another pose than in the scene before, and a prop
// whose state changed since that scene shows the change on screen.
const PAN = 70;
const PARALLAX: Record<Layer, number> = { back: 0.3, mid: 0.65, front: 1 };
// Without the shot's length (a still or a test), the camera and the props use this one.
const LENGTH = 180;
const FIRST_AT = 4;
// Shares of the shot: the props have started coming in by the first, the figure has arrived by the
// second, and a changed prop turns into its new state from the third, all before the middle.
const ARRIVE_WITHIN = 0.25;
const MOVE = 0.25;
const CHANGE_AT = 0.3;
const CHANGE_FRAMES = 12;
// How far a prop travels as it comes in: along the floor, down onto a surface, or swinging on its hook.
const SLIDE = 260;
const DROP = 160;
const SWING = 24;
// Where the figure stands: first NEAR beside the prop it is about (left, then right), then at home,
// then the nearest place on a GRID within BOUNDS, at least MIN_MOVE from where it stood in the scene
// before. Its whole box in its pose (body, arms and hands, figures.reachOf) keeps MARGIN clear of every
// surface, every prop and a companion's reach, and of the labels too when some place allows it. The
// pose is the scene's at the first place where it fits, else the next of CYCLE that fits somewhere,
// never the one the scene before took. A walking pose with nowhere to go walks in from WALK_IN.
const NEAR = 250;
const BOUNDS = [140, 1780];
const MIN_MOVE = 200;
const GRID = 20;
const MARGIN = 16;
const WALK_IN = 160;
const CYCLE: Pose[] = ["point", "present", "hold", "think"];
// The companion stands this far left of home, at this size (the Companion below).
const COMPANION = { left: 290, scale: 0.88 };
const LABEL = { size: 34, perChar: 19, pad: 44, height: 56 };

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const smooth = (t: number) => t * t * (3 - 2 * t);

/**
 * The slot each prop takes: the first free one that holds its placement, in the order the props are
 * listed; a prop no free slot fits then takes the first one left. There are as many slots as props
 * a scene may hold, so none is ever dropped.
 */
export const slotsFor = (placed: PlacedProp[], slots: Slot[]): Slot[] => {
  const free = [...slots];
  const take = (slot: Slot | undefined) => slot && free.splice(free.indexOf(slot), 1)[0];
  const fitting = placed.map((prop) => take(free.find((slot) => slot.holds.includes(prop.placement))));
  return fitting.map((slot) => slot ?? take(free[0])!);
};

/**
 * How a scene is staged after the ones before it in the video: the prop it is about, where the figure
 * comes from and stands, its pose, and the state each changed prop had before. All of it follows
 * from the scenes' content and order, never from a model's choice.
 */
export type Stage = { focus: string; from: number; station: number; facing: 1 | -1; pose: Pose; was: Map<string, string> };

const meets = (a: Box, b: Box) => a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
const grown = (box: Box) => ({ x: box.x - MARGIN, y: box.y - MARGIN, width: box.width + 2 * MARGIN, height: box.height + 2 * MARGIN });

/** A prop's box where its slot holds it: drawings keep within 280 wide and their top. */
const propBoxOf = (slot: Slot, top: number): Box => ({ x: slot.x - 140 * slot.scale, y: slot.y - top * slot.scale, width: 280 * slot.scale, height: top * slot.scale });

/** A label's box above its prop, kept inside the frame even when its prop stands near an edge. */
const labelBoxOf = (text: string, slot: Slot, top: number): Box => {
  const width = text.length * LABEL.perChar + LABEL.pad;
  const bottom = slot.y - top * slot.scale - 18;
  return { x: Math.min(Math.max(slot.x - width / 2, 40), 1860 - width), y: bottom - LABEL.height, width, height: LABEL.height };
};

/** The figure's box standing at x on the floor line y, in a pose, facing right (1) or left (-1). */
const figureBoxOf = (x: number, y: number, pose: Pose, facing: 1 | -1): Box => {
  const reach = reachOf(pose);
  const [left, right] = facing > 0 ? [reach.left, reach.right] : [-reach.right, -reach.left];
  return { x: x + left, y: y + reach.top, width: right - left, height: -reach.top };
};

const GRID_PLACES = Array.from({ length: (BOUNDS[1] - BOUNDS[0]) / GRID + 1 }, (_, n) => BOUNDS[0] + n * GRID);

export const stagesOf = (scenes: Scene[]): Stage[] =>
  scenes.reduce<Stage[]>((stages, scene, index) => {
    const setting = settingOf(scene.setting);
    const layout = layoutOf(setting.id);
    const placed = propsOf(setting, scene.props);
    const slots = slotsFor(placed, layout.slots);
    const previous = scenes[index - 1];
    const prior = stages[index - 1];
    const home = layout.figure.x;
    // What the scene before showed, when it was drawn in the same setting.
    const shown = new Map(previous && settingOf(previous.setting).id === setting.id ? propsOf(setting, previous.props).map((p) => [p.id, p.state]) : []);
    const fresh = placed.findIndex((prop) => shown.get(prop.id) !== prop.state);
    // A scene showing what the one before showed turns to the prop after the one that scene was about.
    const repeats = scene.repeats === true || fresh < 0;
    const turn = (placed.findIndex((prop) => prop.id === prior?.focus) + 1) % Math.max(1, placed.length);
    const focus = placed.length ? (repeats ? turn : fresh) : -1;
    const target = focus < 0 ? home + NEAR : slots[focus].x;
    const near = target - NEAR;
    const nearest = [...GRID_PLACES].sort((a, b) => Math.abs(a - near) - Math.abs(b - near));
    const places = [near, target + NEAR, home, ...nearest].filter((x) => x >= BOUNDS[0] && x <= BOUNDS[1]);
    const moved = places.filter((x) => !prior || Math.abs(x - prior.station) >= MIN_MOVE);
    // The figure turns to the prop it is about.
    const facingAt = (x: number): 1 | -1 => (focus >= 0 && target < x ? -1 : 1);
    const wanted = poseOf(scene.pose, scene.mood) as Pose;
    const after = CYCLE.indexOf(wanted) + 1;
    const poses = [...new Set([wanted, ...CYCLE.slice(after), ...CYCLE.slice(0, after)])].filter((pose) => pose !== prior?.pose);
    const tops = placed.map((prop) => drawingOf(prop.id)?.top ?? 0);
    // A companion holds or presents beside the protagonist: room for the wider of the two, at its size.
    const reach = figureBoxOf(0, 0, "present", 1);
    const companion = scene.companion
      ? [{ x: home - COMPANION.left + reach.x * COMPANION.scale, y: layout.figure.y + reach.y * COMPANION.scale, width: reach.width * COMPANION.scale, height: reach.height * COMPANION.scale }]
      : [];
    const hard = [...layout.surfaces, ...slots.map((slot, n) => propBoxOf(slot, tops[n])), ...companion].map(grown);
    // Labels draw over the figure, so they need no margin: only that no hand reaches under one.
    const labels = placed.flatMap((prop, n) => (prop.label ? [labelBoxOf(prop.label, slots[n], tops[n])] : []));
    const fits = (avoid: Box[]) => (x: number, pose: Pose) => avoid.every((box) => !meets(figureBoxOf(x, layout.figure.y, pose, facingAt(x)), box));
    const choose = () => {
      for (const fit of [fits([...hard, ...labels]), fits(hard)]) {
        for (const pose of poses) for (const x of moved) if (fit(x, pose)) return { x, pose };
      }
      return { x: moved[0] ?? home, pose: poses[0] };
    };
    const { x: station, pose } = choose();
    const facing = facingAt(station);
    const was = new Map(placed.flatMap((prop) => (shown.has(prop.id) && shown.get(prop.id) !== prop.state ? [[prop.id, shown.get(prop.id)!]] : [])));
    return [...stages, { focus: placed[focus]?.id ?? "", from: prior?.station ?? home, station, facing, pose, was }];
  }, []);


/** Where a prop comes in from, by what holds it, as it has entered by this share (a spring, so past 1 a little). */
const arrivalOf = (placement: string, enter: number, top: number) => {
  // Whole units, and never -0, so a settled prop reads translate(0 0) or rotate(0 ...).
  const away = (distance: number) => Math.round((1 - enter) * distance) || 0;
  if (placement === "wall") return `rotate(${-away(SWING) || 0} 0 ${-top})`;
  if (placement === "surface") return `translate(0 ${-away(DROP) || 0})`;
  return `translate(${away(SLIDE)} 0)`;
};

type PropViewProps = { prop: PlacedProp; slot: Slot; at: number; changeAt: number; was?: string; focus: boolean; frame: number; fps: number };

/** A prop's label, drawn over the figures so no one standing by the prop ever hides it. */
const PropLabel = ({ prop, slot, at, focus, frame, fps }: Omit<PropViewProps, "changeAt" | "was">) => {
  const top = drawingOf(prop.id)?.top;
  if (top === undefined || !prop.label) return null;
  const box = labelBoxOf(prop.label, slot, top);
  return (
    <g opacity={Math.min(1, entered(frame, at + 8, fps, 12))}>
      <rect {...box} rx="16" fill={C.panel} stroke={focus ? C.accent : C.deskEdge} strokeWidth={focus ? 6 : 4} />
      <text x={box.x + box.width / 2} y={box.y + box.height - 17} textAnchor="middle" fontFamily={FONT} fontWeight="700" fontSize={LABEL.size} fill={C.ink}>
        {prop.label}
      </text>
    </g>
  );
};

const PropView = ({ prop, slot, at, changeAt, was, focus, frame, fps }: PropViewProps) => {
  const drawing = drawingOf(prop.id);
  if (!drawing) return null;
  const { Drawn, top } = drawing;
  const enter = entered(frame, at, fps, 12);
  const opacity = Math.min(1, enter * 2);
  // A prop that changed since the scene before shows its old state, then fades into the new one.
  const change = was ? interpolate(frame, [changeAt, changeAt + CHANGE_FRAMES], [0, 1], clamp) : 1;
  const burst = was ? interpolate(frame, [changeAt, changeAt + 2 * CHANGE_FRAMES], [0, 1], clamp) : 1;
  return (
    <g data-prop={prop.id} data-state={prop.state} transform={`translate(${slot.x} ${slot.y})`}>
      <g opacity={opacity} transform={arrivalOf(prop.placement, enter, top)}>
        <g transform={`scale(${slot.scale})`}>
          {/* The prop the scene is about glows softly behind it. */}
          {focus && <ellipse cy={-top / 2} rx={top * 0.42} ry={top * 0.5} fill={C.soft} opacity={0.16 + 0.06 * Math.sin(frame / 9)} />}
          {burst > 0 && burst < 1 && <circle cy={-top / 2} r={top * (0.3 + 0.5 * burst)} fill="none" stroke={C.soft} strokeWidth={14 * (1 - burst)} />}
          {change < 1 && (
            <g opacity={1 - change}>
              <Drawn state={was!} frame={frame} />
            </g>
          )}
          {change > 0 && (change < 1 ? <g opacity={change}><Drawn state={prop.state} frame={frame} /></g> : <Drawn state={prop.state} frame={frame} />)}
        </g>
      </g>
    </g>
  );
};

const Companion = ({ who, mood, pose, outfit, frame }: { who: Scene["companion"]; mood: Mood; pose: Pose; outfit: Outfit; frame: number }) => {
  if (who === "robot") {
    return (
      <g data-character="robot" data-mood={mood} transform="scale(0.7) translate(-520 -790)">
        <Robot mood={mood} frame={frame} />
      </g>
    );
  }
  if (who !== "female" && who !== "male") return null;
  // A human companion works beside the protagonist rather than mirroring their pose.
  return (
    <g transform={`scale(${COMPANION.scale})`}>
      <Person who={who} mood={mood} pose={pose === "hold" ? "present" : "hold"} outfit={outfit} frame={frame + 37} />
    </g>
  );
};

type StageProps = { scene: Scene; before?: Scene[]; setting: CatalogSetting; frame: number; fps: number; frames?: number };

/** A scene in its setting, after the scenes before it: backdrop, figures and props, under a slow drift. */
export const StageView = ({ scene, before = [], setting, frame, fps, frames }: StageProps) => {
  const layout = layoutOf(setting.id);
  const placed = propsOf(setting, scene.props);
  const stage = stagesOf([...before, scene]).at(-1)!;
  const length = frames ?? LENGTH;
  const t = smooth(Math.min(1, Math.max(0, frame / length)));
  const outfit = outfitOf(setting.id);
  const gap = Math.max(8, Math.floor((length * ARRIVE_WITHIN) / Math.max(1, placed.length)));
  // A walking pose walks in over the whole shot; any other arrives early and then takes its pose.
  const walking = stage.pose === "walk";
  const from = walking && stage.from === stage.station ? stage.station - WALK_IN : stage.from;
  const arrive = walking ? length : Math.round(length * MOVE);
  const x = interpolate(frame, [0, arrive], [from, stage.station], { ...clamp, easing: Easing.inOut(Easing.cubic) });
  const pose: Pose = frame < arrive && from !== stage.station ? "walk" : stage.pose;
  const who = scene.protagonist === "male" ? "male" : "female";
  const slots = slotsFor(placed, layout.slots);
  const inLayer = (layer: Layer, View: typeof PropView | typeof PropLabel = PropView) =>
    placed.map((prop, index) => {
      if (slots[index].layer !== layer) return null;
      const at = FIRST_AT + index * gap;
      const changeAt = Math.max(at + 10, Math.round(length * CHANGE_AT));
      return <View key={index} prop={prop} slot={slots[index]} at={at} changeAt={changeAt} was={stage.was.get(prop.id)} focus={prop.id === stage.focus} frame={frame} fps={fps} />;
    });
  // Each scene drifts the other way from the one before, centred at its middle.
  const direction = before.length % 2 === 0 ? 1 : -1;
  const shifted = (layer: Layer) => `translate(${(direction * (0.5 - t) * PAN * PARALLAX[layer]).toFixed(2)} 0)`;
  return (
    <div data-setting={setting.id} style={{ position: "relative", width: 1920, height: 1080, overflow: "hidden", fontFamily: FONT, color: C.ink }}>
      <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{ position: "absolute", left: 0, top: 0 }}>
        <g data-layer="back" transform={shifted("back")}>
          <layout.Back frame={frame} />
          {inLayer("back")}
        </g>
        <g data-layer="mid" transform={shifted("mid")}>
          <layout.Mid frame={frame} />
          {inLayer("mid")}
          {scene.companion && (
            <g transform={`translate(${layout.figure.x - COMPANION.left} ${layout.figure.y - 10})`}>
              <Companion who={scene.companion} mood={scene.mood} pose={stage.pose} outfit={outfit} frame={frame} />
            </g>
          )}
          <g transform={`translate(${x.toFixed(1)} ${layout.figure.y})`}>
            <Person who={who} mood={scene.mood} pose={pose} outfit={outfit} frame={frame} facing={frame < arrive ? (stage.station < from ? -1 : 1) : stage.facing} />
          </g>
        </g>
        <g data-layer="front" transform={shifted("front")}>
          {inLayer("front")}
        </g>
        {(["back", "mid", "front"] as const).map((layer) => (
          <g key={layer} transform={shifted(layer)}>
            {inLayer(layer, PropLabel)}
          </g>
        ))}
      </svg>
    </div>
  );
};
