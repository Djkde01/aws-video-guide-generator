import { Easing, interpolate } from "remotion";
import { layoutOf, type Box, type Layer, type Slot } from "./backdrops";
import { CATALOG, placementOf, poseOf, propsOf, settingOf, type CatalogSetting, type PlacedProp } from "./catalog";
import { drawingOf } from "./drawings";
import { outfitOf, Person, reachOf, Robot, type Outfit, type Pose } from "./figures";
import type { Mood, Scene } from "./props";
import { entered, FADE_FRAMES, FONT, SCENE_COLORS as C } from "./theme";

// A scene staged in its setting. The setting never changes size or place: the camera only drifts
// sideways, the back layer least and the front most, and never zooms. What changes from one scene to
// the next happens inside it. Between two scenes each prop stays, comes in or leaves: one that stays
// keeps its place and is there from the first frame, one that leaves goes out the way it came in, and
// one that comes in takes a free place of its kind. The figure walks to the prop the scene is about and
// takes another pose than in the scene before, and a prop whose state changed shows the change.
const PAN = 70;
const PARALLAX: Record<Layer, number> = { back: 0.3, mid: 0.65, front: 1 };
// Every prop, its glow and its label keep this far inside the frame at either end of the drift.
const FRAME_MARGIN = 60;

/** How far a layer drifts each way from its place over a shot. */
export const driftOf = (layer: Layer) => 0.5 * PAN * PARALLAX[layer];
// Without the shot's length (a still or a test), the camera and the props use this one.
const LENGTH = 180;
// The shot fades in over the one before for its first frames (Video.tsx): props start moving after that.
const FIRST_AT = FADE_FRAMES;
// Shares of the shot: the props leaving take the first, from the fade on, the ones coming in have
// started by the second, the figure has arrived by the third, and a changed prop turns into its new state from the
// fourth, all before the middle. A walking pose arrives at the middle.
const EXIT_WITHIN = 0.15;
const ARRIVE_WITHIN = 0.25;
const MOVE = 0.25;
const CHANGE_AT = 0.3;
const CHANGE_FRAMES = 12;
// How far a prop travels as it comes in or leaves: along the floor from its side of the frame, down
// onto or up off a surface, or swinging on its hook.
const SLIDE = 100;
const DROP = 100;
const SWING = 20;
// Where the figure stands: first NEAR beside the prop it is about (left, then right), then at home,
// then the nearest place on a GRID within BOUNDS, at least MIN_MOVE from where it stood in the scene
// before (where it stood, in a new pose, when nowhere else fits). Its whole box in its pose (body, arms
// and hands, figures.reachOf) keeps MARGIN clear of every surface and of every prop where it rests and
// along its way in or out, and of the labels too when some place allows it; with a companion, only at a
// place that leaves the companion room. The pose is the scene's at the first place where it fits, else
// the next of CYCLE that fits somewhere, never the one the scene before took. With no room for a
// companion, a floor prop coming in tries another free floor place; with none anywhere, the scene goes
// on without its companion rather than draw one figure over another. A walking pose with nowhere to go
// walks in from WALK_IN.
const NEAR = 250;
const BOUNDS = [140, 1780];
// The figure's whole box keeps this far inside the frame.
const EDGE = 120;
const MIN_MOVE = 200;
const GRID = 10;
const MARGIN = 16;
const WALK_IN = 160;
const CYCLE: Pose[] = ["point", "present", "hold", "think"];
// A companion stands like the protagonist, at this size, in a narrow pose (holding or thinking) so its
// arms stay close: where it stood in the scene before while that place stays clear, else on the other
// side of the prop in focus from the protagonist, nearest it, facing it. The protagonist picks first.
const COMPANION = { scale: 0.88, poses: ["hold", "think"] as Pose[] };
const LABEL = { size: 34, perChar: 19, pad: 44, height: 56 };

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const smooth = (t: number) => t * t * (3 - 2 * t);

/**
 * How a scene is staged after the ones before it in the video: the place of each of its props, the
 * props leaving and the ones that must wait for one to leave, the prop it is about, where the figure
 * comes from and stands, its pose, each label's box, and the state each changed prop had before. All
 * of it follows from the scenes' content and order, never from a model's choice.
 */
export type Stage = {
  slots: Slot[];
  stays: Set<string>;
  exits: { prop: PlacedProp; slot: Slot }[];
  waits: Set<string>;
  labels: (Box | null)[];
  focus: string;
  from: number;
  station: number;
  facing: 1 | -1;
  pose: Pose;
  companion: { x: number; pose: Pose; facing: 1 | -1 } | null;
  was: Map<string, string>;
};

const meets = (a: Box, b: Box) => a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
const grown = (box: Box) => ({ x: box.x - MARGIN, y: box.y - MARGIN, width: box.width + 2 * MARGIN, height: box.height + 2 * MARGIN });

/** A prop's box where its slot holds it: drawings keep within 280 wide and their top. */
const propBoxOf = (slot: Slot, top: number): Box => ({ x: slot.x - 140 * slot.scale, y: slot.y - top * slot.scale, width: 280 * slot.scale, height: top * slot.scale });

/** A label's box above its prop, kept inside the frame's margin at either end of its layer's drift. */
const labelBoxOf = (text: string, slot: Slot, top: number): Box => {
  const width = text.length * LABEL.perChar + LABEL.pad;
  const bottom = slot.y - top * slot.scale - 18;
  const edge = FRAME_MARGIN + driftOf(slot.layer);
  return { x: Math.min(Math.max(slot.x - width / 2, edge), 1920 - edge - width), y: bottom - LABEL.height, width, height: LABEL.height };
};

/** Each prop's label box, in order, lifted a row at a time above any earlier one it would meet. */
const labelsOf = (placed: PlacedProp[], slots: Slot[], tops: number[]) =>
  placed.reduce<(Box | null)[]>((done, prop, n) => {
    if (!prop.label) return [...done, null];
    let box = labelBoxOf(prop.label, slots[n], tops[n]);
    while (done.some((other) => other && meets(box, other))) box = { ...box, y: box.y - LABEL.height - 8 };
    return [...done, box];
  }, []);

/** The side of the frame a prop at x slides in from and out to along the floor. */
const sideOf = (slot: Slot) => (slot.x < 960 ? -1 : 1);

/** A box turned by angle degrees around cx cy, as the box that holds it. */
const turned = (box: Box, angle: number, cx: number, cy: number): Box => {
  const a = (angle * Math.PI) / 180;
  const corners = [[box.x, box.y], [box.x + box.width, box.y], [box.x, box.y + box.height], [box.x + box.width, box.y + box.height]].map(([x, y]) => [
    cx + (x - cx) * Math.cos(a) - (y - cy) * Math.sin(a),
    cy + (x - cx) * Math.sin(a) + (y - cy) * Math.cos(a),
  ]);
  const xs = corners.map(([x]) => x);
  const ys = corners.map(([, y]) => y);
  return { x: Math.min(...xs), y: Math.min(...ys), width: Math.max(...xs) - Math.min(...xs), height: Math.max(...ys) - Math.min(...ys) };
};

const union = (a: Box, b: Box): Box => {
  const x = Math.min(a.x, b.x);
  const y = Math.min(a.y, b.y);
  return { x, y, width: Math.max(a.x + a.width, b.x + b.width) - x, height: Math.max(a.y + a.height, b.y + b.height) - y };
};

/** The box a prop sweeps in a place, from where it starts coming in (or ends leaving) to where it rests. */
export const travelOf = (slot: Slot, placement: string, top: number): Box => {
  const box = propBoxOf(slot, top);
  if (placement === "wall") return union(box, turned(box, -SWING, slot.x, slot.y - top * slot.scale));
  if (placement === "surface") return union(box, { ...box, y: box.y - DROP });
  return union(box, { ...box, x: box.x + sideOf(slot) * SLIDE });
};

/**
 * Each prop's place after the scene before: a prop that stays keeps its place; one that comes in takes
 * a free place of its kind that no prop just left, else one a prop just left (and waits for it to go),
 * else any free place. Among those it takes the one farthest from the places already taken, so labels
 * stand apart; the first of the layout's order when none is taken yet. A prop that left goes out from
 * where it was.
 */
const placesOf = (placed: PlacedProp[], slots: Slot[], before: PlacedProp[], held: Slot[]) => {
  const kept = new Map(before.map((prop, n) => [prop.id, held[n]]));
  const ids = new Set(placed.map((prop) => prop.id));
  const exits = before.flatMap((prop, n) => (ids.has(prop.id) ? [] : [{ prop, slot: held[n] }]));
  const vacated = new Set(exits.map((exit) => exit.slot));
  const chosen: (Slot | undefined)[] = placed.map((prop) => kept.get(prop.id));
  const taken = new Set(chosen);
  const waits = new Set<string>();
  placed.forEach((prop, n) => {
    if (chosen[n]) return;
    const occupied = [...taken].filter((slot) => slot !== undefined);
    const room = (slot: Slot) => Math.min(Infinity, ...occupied.map((other) => Math.abs(other.x - slot.x)));
    // The farthest from what is taken, the first in the layout's order on a tie.
    const farthest = (options: Slot[]) => options.reduce<Slot | undefined>((best, slot) => (!best || room(slot) > room(best) ? slot : best), undefined);
    const free = slots.filter((slot) => !taken.has(slot));
    const kind = free.filter((slot) => slot.holds.includes(prop.placement));
    const slot = farthest(kind.filter((s) => !vacated.has(s))) ?? farthest(kind) ?? farthest(free.filter((s) => !vacated.has(s))) ?? free[0];
    if (vacated.has(slot)) waits.add(prop.id);
    chosen[n] = slot;
    taken.add(slot);
  });
  return { chosen: chosen as Slot[], exits, waits };
};


/** The figure's box standing at x on the floor line y, in a pose, facing right (1) or left (-1). */
const figureBoxOf = (x: number, y: number, pose: Pose, facing: 1 | -1): Box => {
  const reach = reachOf(pose);
  const [left, right] = facing > 0 ? [reach.left, reach.right] : [-reach.right, -reach.left];
  return { x: x + left, y: y + reach.top, width: right - left, height: -reach.top };
};

const GRID_PLACES = Array.from({ length: (BOUNDS[1] - BOUNDS[0]) / GRID + 1 }, (_, n) => BOUNDS[0] + n * GRID);

// Every frame of a shot stages the same scenes again: the last few stagings, by their scenes.
const STAGED = new Map<string, Stage[]>();

export const stagesOf = (scenes: Scene[]): Stage[] => {
  const key = JSON.stringify(scenes);
  const known = STAGED.get(key);
  if (known) return known;
  const stages = staging(scenes);
  if (STAGED.size >= 64) STAGED.delete(STAGED.keys().next().value!);
  STAGED.set(key, stages);
  return stages;
};

const staging = (scenes: Scene[]): Stage[] =>
  scenes.reduce<Stage[]>((stages, scene, index) => {
    const setting = settingOf(scene.setting);
    const layout = layoutOf(setting.id);
    const placed = propsOf(setting, scene.props);
    const previous = scenes[index - 1];
    const prior = stages[index - 1];
    const home = layout.figure.x;
    // What the scene before showed, and where, when it was drawn in the same setting.
    const before = previous && settingOf(previous.setting).id === setting.id ? propsOf(setting, previous.props) : [];
    const { chosen, exits, waits } = placesOf(placed, layout.slots, before, before.length ? prior.slots : []);
    const shown = new Map(before.map((p) => [p.id, p.state]));
    const fresh = placed.findIndex((prop) => shown.get(prop.id) !== prop.state);
    // A scene showing what the one before showed turns to the prop after the one that scene was about.
    const repeats = scene.repeats === true || fresh < 0;
    const turn = (placed.findIndex((prop) => prop.id === prior?.focus) + 1) % Math.max(1, placed.length);
    const focus = placed.length ? (repeats ? turn : fresh) : -1;
    const wanted = poseOf(scene.pose, scene.mood) as Pose;
    const after = CYCLE.indexOf(wanted) + 1;
    const poses = [...new Set([wanted, ...CYCLE.slice(after), ...CYCLE.slice(0, after)])].filter((pose) => pose !== prior?.pose);
    const tops = placed.map((prop) => drawingOf(prop.id)?.top ?? 0);
    const inside = (box: Box) => box.x >= EDGE && box.x + box.width <= 1920 - EDGE;
    // Where the companion stood in the scene before, when that scene was in this setting with one.
    const stood = previous && settingOf(previous.setting).id === setting.id ? (prior?.companion ?? null) : null;

    /** The figures' places with the props in these places, or undefined when a companion finds no room. */
    const staged = (slots: Slot[], company = true) => {
      const target = focus < 0 ? home + NEAR : slots[focus].x;
      // Beside the prop, on its side away from the nearer edge of the frame first.
      const sides = [target - NEAR, target + NEAR].sort((a, b) => Math.abs(a - 960) - Math.abs(b - 960));
      const nearest = [...GRID_PLACES].sort((a, b) => Math.abs(a - sides[0]) - Math.abs(b - sides[0]));
      const places = [...sides, home, ...nearest].filter((x) => x >= BOUNDS[0] && x <= BOUNDS[1]);
      const moved = places.filter((x) => !prior || Math.abs(x - prior.station) >= MIN_MOVE);
      // The figures turn to the prop it is about.
      const facingAt = (x: number): 1 | -1 => (focus >= 0 && target < x ? -1 : 1);
      // The props where they rest and all along their way in or out, the ones leaving too.
      const paths = [...placed.map((prop, n) => travelOf(slots[n], prop.placement, tops[n])), ...exits.map(({ prop, slot }) => travelOf(slot, prop.placement, drawingOf(prop.id)?.top ?? 0))];
      const hard = [...layout.surfaces, ...paths].map(grown);
      // Labels draw over the figures, so they need no margin: only that no hand reaches under one.
      const labels = labelsOf(placed, slots, tops);
      const words = labels.filter((box) => box !== null);
      const fits = (box: Box, avoid: Box[]) => inside(box) && avoid.every((other) => !meets(box, other));
      const companionAt = (x: number, pose: Pose, facing: 1 | -1): Box => {
        const box = figureBoxOf(0, 0, pose, facing);
        const s = COMPANION.scale;
        return { x: x + box.x * s, y: layout.figure.y - 10 + box.y * s, width: box.width * s, height: box.height * s };
      };
      // The companion faces the prop in focus (or where the protagonist heads with none).
      const turned = (cx: number): 1 | -1 => (target < cx ? -1 : 1);
      // Where the companion fits the furniture and the props (and the labels, first), pose by pose.
      const room = (extra: Box[]) => new Map(GRID_PLACES.map((cx) => [cx, COMPANION.poses.filter((p) => fits(companionAt(cx, p, turned(cx)), [...hard, ...extra]))]));
      const rooms = scene.companion && company ? [room(words), room([])] : [];
      const byTarget = [...GRID_PLACES].sort((a, b) => Math.abs(a - target) - Math.abs(b - target));
      /** Room for the companion beside the protagonist standing at x: null with no companion, undefined with no room. */
      const companionFor = (x: number, pose: Pose) => {
        if (!rooms.length) return null;
        const mine = grown(figureBoxOf(x, layout.figure.y, pose, facingAt(x)));
        // Another narrow pose than the protagonist's first.
        const narrow = [...COMPANION.poses].sort((a) => (a === pose ? 1 : -1));
        const clear = (cx: number, p: Pose) => !meets(companionAt(cx, p, turned(cx)), mine);
        if (stood) {
          for (const p of narrow) if (fits(companionAt(stood.x, p, turned(stood.x)), [...hard, mine])) return { x: stood.x, pose: p, facing: turned(stood.x) };
        }
        // The other side of the prop from the protagonist first, nearest the prop.
        const side = Math.sign(x - target);
        const spots = [...byTarget.filter((cx) => Math.sign(cx - target) !== side), ...byTarget.filter((cx) => Math.sign(cx - target) === side)];
        for (const fitting of rooms) {
          for (const cx of spots) {
            for (const p of narrow) if (fitting.get(cx)!.includes(p) && clear(cx, p)) return { x: cx, pose: p, facing: turned(cx) };
          }
        }
        return undefined;
      };
      const tiers: [Box[], number[]][] = [[[...hard, ...words], moved], [hard, moved], [hard, places]];
      for (const [avoid, xs] of tiers) {
        for (const pose of poses) {
          for (const x of xs) {
            if (!fits(figureBoxOf(x, layout.figure.y, pose, facingAt(x)), avoid)) continue;
            const companion = companionFor(x, pose);
            if (companion !== undefined) return { slots, labels, station: x, pose, facing: facingAt(x), companion };
          }
        }
      }
      return undefined;
    };
    // With no room for the companion, a floor prop coming in takes another free floor place, one at a time.
    const taken = new Set([...chosen, ...exits.map((exit) => exit.slot)]);
    const others = placed.flatMap((prop, n) =>
      prop.placement === "floor" && !shown.has(prop.id)
        ? layout.slots.filter((slot) => slot.holds.includes("floor") && !taken.has(slot)).map((slot) => chosen.map((s, k) => (k === n ? slot : s)))
        : [],
    );
    const found = [chosen, ...others].reduce<ReturnType<typeof staged>>((done, slots) => done ?? staged(slots), undefined);
    // Never one figure over another: with no room anywhere, the scene goes on without its companion.
    const { slots, labels, station, pose, facing, companion } = found ??
      staged(chosen, false) ?? { slots: chosen, labels: labelsOf(placed, chosen, tops), station: home, pose: poses[0], facing: 1 as const, companion: null };
    const was = new Map(placed.flatMap((prop) => (shown.has(prop.id) && shown.get(prop.id) !== prop.state ? [[prop.id, shown.get(prop.id)!]] : [])));
    const stays = new Set(placed.filter((prop) => shown.has(prop.id)).map((prop) => prop.id));
    return [...stages, { slots, stays, exits, waits, labels, focus: placed[focus]?.id ?? "", from: prior?.station ?? home, station, facing, pose, companion, was }];
  }, []);


/**
 * Where a prop is on its way in or out, by what holds it, as it is in by this share (a spring coming
 * in, so past 1 a little): along the floor from its side, down onto a surface, swinging on its hook.
 */
const arrivalOf = (placement: string, enter: number, slot: Slot, top: number) => {
  // Whole units, and never -0, so a settled prop reads translate(0 0) or rotate(0 ...).
  const away = (distance: number) => Math.round((1 - enter) * distance) || 0;
  if (placement === "wall") return `rotate(${-away(SWING) || 0} 0 ${-Math.round(top * slot.scale)})`;
  if (placement === "surface") return `translate(0 ${-away(DROP) || 0})`;
  return `translate(${sideOf(slot) * away(SLIDE) || 0} 0)`;
};

/** A prop's label, drawn over the figures so no one standing by the prop ever hides it. */
const PropLabel = ({ prop, box, at, focus, frame, fps }: { prop: PlacedProp; box: Box | null; at: number; focus: boolean; frame: number; fps: number }) => {
  if (!box) return null;
  return (
    <g data-label={prop.id} opacity={at < 0 ? 1 : Math.min(1, entered(frame, at + 8, fps, 12))}>
      <rect {...box} rx="16" fill={C.panel} stroke={focus ? C.accent : C.deskEdge} strokeWidth={focus ? 6 : 4} />
      <text x={box.x + box.width / 2} y={box.y + box.height - 17} textAnchor="middle" fontFamily={FONT} fontWeight="700" fontSize={LABEL.size} fill={C.ink}>
        {prop.label}
      </text>
    </g>
  );
};

type PropViewProps = { prop: PlacedProp; slot: Slot; enter: number; leaving?: boolean; changeAt: number; was?: string; focus: boolean; frame: number };

/** A prop in its place, in by this share: 1 when it stays, rising from 0 coming in, falling to 0 leaving. */
const PropView = ({ prop, slot, enter, leaving = false, changeAt, was, focus, frame }: PropViewProps) => {
  const drawing = drawingOf(prop.id);
  if (!drawing) return null;
  const { Drawn, top } = drawing;
  // Coming in it shows by halfway; leaving it fades all along its way out.
  const opacity = leaving ? enter : Math.min(1, enter * 2);
  // A prop that changed since the scene before shows its old state, then fades into the new one.
  const change = was ? interpolate(frame, [changeAt, changeAt + CHANGE_FRAMES], [0, 1], clamp) : 1;
  const burst = was ? interpolate(frame, [changeAt, changeAt + 2 * CHANGE_FRAMES], [0, 1], clamp) : 1;
  return (
    <g {...{ [leaving ? "data-leaving" : "data-prop"]: prop.id }} data-state={prop.state} transform={`translate(${slot.x} ${slot.y})`}>
      <g opacity={opacity} transform={arrivalOf(prop.placement, enter, slot, top)}>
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

/** A companion at its size; the robot hovers within the room a person would take. */
const Companion = ({ who, mood, pose, facing, outfit, frame }: { who: Scene["companion"]; mood: Mood; pose: Pose; facing: 1 | -1; outfit: Outfit; frame: number }) => {
  if (who === "robot") {
    return (
      <g data-character="robot" data-mood={mood} transform={`scale(${(0.7 / COMPANION.scale).toFixed(4)}) translate(-520 -790)`}>
        <Robot mood={mood} frame={frame} />
      </g>
    );
  }
  if (who !== "female" && who !== "male") return null;
  return <Person who={who} mood={mood} pose={pose} outfit={outfit} frame={frame + 37} facing={facing} />;
};

type StageProps = { scene: Scene; before?: Scene[]; setting: CatalogSetting; frame: number; fps: number; frames?: number };

/** A scene in its setting, after the scenes before it: backdrop, figures and props, under a slow drift. */
export const StageView = ({ scene, before = [], setting, frame, fps, frames }: StageProps) => {
  const layout = layoutOf(setting.id);
  const placed = propsOf(setting, scene.props);
  const stages = stagesOf([...before, scene]);
  const stage = stages.at(-1)!;
  // A companion who was there in the scene before steps over to its new place with the protagonist.
  const companionFrom = stages.at(-2)?.companion && before.at(-1) && settingOf(before.at(-1)!.setting).id === setting.id ? stages.at(-2)!.companion!.x : stage.companion?.x ?? 0;
  const length = frames ?? LENGTH;
  const t = smooth(Math.min(1, Math.max(0, frame / length)));
  const outfit = outfitOf(setting.id);
  const kept = stage.stays;
  const coming = placed.filter((prop) => !kept.has(prop.id));
  const exitEnd = FIRST_AT + Math.max(8, Math.round(length * EXIT_WITHIN));
  const gap = Math.max(8, Math.floor((length * ARRIVE_WITHIN) / Math.max(1, coming.length)));
  // A walking pose walks in until the middle; any other arrives early and then takes its pose.
  const walking = stage.pose === "walk";
  const from = walking && stage.from === stage.station ? stage.station - WALK_IN : stage.from;
  const arrive = Math.round(length * (walking ? 0.5 : MOVE));
  const x = interpolate(frame, [0, arrive], [from, stage.station], { ...clamp, easing: Easing.inOut(Easing.cubic) });
  const companionX = interpolate(frame, [0, Math.round(length * MOVE)], [companionFrom, stage.companion?.x ?? 0], { ...clamp, easing: Easing.inOut(Easing.cubic) });
  const pose: Pose = frame < arrive && from !== stage.station ? "walk" : stage.pose;
  const who = scene.protagonist === "male" ? "male" : "female";
  const { slots } = stage;
  // A prop that stays is there from the first frame; the ones coming in follow one another, each after
  // the prop leaving its place has gone.
  const startOf = (prop: PlacedProp) => {
    if (kept.has(prop.id)) return -1;
    const at = FIRST_AT + coming.indexOf(prop) * gap;
    return stage.waits.has(prop.id) ? Math.max(at, exitEnd + 2) : at;
  };
  const changeAt = Math.round(length * CHANGE_AT);
  const inLayer = (layer: Layer) => [
    ...stage.exits.map(({ prop, slot }) =>
      slot.layer === layer && frame < exitEnd ? (
        <PropView key={`out-${prop.id}`} prop={prop} slot={slot} leaving enter={interpolate(frame, [FIRST_AT, exitEnd], [1, 0], { ...clamp, easing: Easing.inOut(Easing.quad) })} changeAt={0} focus={false} frame={frame} />
      ) : null,
    ),
    ...placed.map((prop, index) => {
      if (slots[index].layer !== layer) return null;
      const at = startOf(prop);
      const enter = at < 0 ? 1 : entered(frame, at, fps, 12);
      return <PropView key={prop.id} prop={prop} slot={slots[index]} enter={enter} changeAt={changeAt} was={stage.was.get(prop.id)} focus={prop.id === stage.focus} frame={frame} />;
    }),
  ];
  const labelsIn = (layer: Layer) =>
    placed.map((prop, index) =>
      slots[index].layer === layer ? <PropLabel key={prop.id} prop={prop} box={stage.labels[index]} at={startOf(prop)} focus={prop.id === stage.focus} frame={frame} fps={fps} /> : null,
    );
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
          {stage.companion && (
            <g data-companion={scene.companion} data-pose={stage.companion.pose} data-facing={stage.companion.facing} transform={`translate(${companionX.toFixed(1)} ${layout.figure.y - 10})`}>
              <g transform={`scale(${COMPANION.scale})`}>
                <Companion who={scene.companion} mood={scene.mood} pose={stage.companion.pose} facing={stage.companion.facing} outfit={outfit} frame={frame} />
              </g>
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
          <g key={layer} data-labels={layer} transform={shifted(layer)}>
            {labelsIn(layer)}
          </g>
        ))}
      </svg>
    </div>
  );
};

/**
 * A setting with every place filled, each by a prop of the kind it holds, glowing and with a label as
 * long as the catalog allows, at the far end of the drift: what a person checks a backdrop against.
 * Never part of a video, whose scenes hold at most the catalog's limit of props.
 */
export const SettingView = ({ setting, drift = 1 }: { setting: CatalogSetting; drift?: -1 | 0 | 1 }) => {
  const layout = layoutOf(setting.id);
  const longest = "Etiqueta de veinticuatro".slice(0, CATALOG.limits.label_chars);
  const placed: PlacedProp[] = layout.slots.map((slot, n) => {
    const kind = setting.props.filter((prop) => slot.holds.includes(placementOf(prop)));
    const prop = kind[layout.slots.slice(0, n).filter((other) => other.holds.join() === slot.holds.join()).length % Math.max(1, kind.length)] ?? setting.props[0];
    return { id: prop.id, state: prop.states[1] ?? prop.states[0], label: longest, placement: placementOf(prop) };
  });
  const tops = placed.map((prop) => drawingOf(prop.id)?.top ?? 0);
  const labels = labelsOf(placed, layout.slots, tops);
  const shifted = (layer: Layer) => `translate(${drift * driftOf(layer)} 0)`;
  const inLayer = (layer: Layer) =>
    placed.map((prop, n) => (layout.slots[n].layer === layer ? <PropView key={n} prop={prop} slot={layout.slots[n]} enter={1} changeAt={0} focus frame={0} /> : null));
  return (
    <div data-setting={setting.id} style={{ position: "relative", width: 1920, height: 1080, overflow: "hidden", fontFamily: FONT, color: C.ink }}>
      <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{ position: "absolute", left: 0, top: 0 }}>
        {(["back", "mid", "front"] as const).map((layer) => (
          <g key={layer} transform={shifted(layer)}>
            {layer === "back" && <layout.Back frame={0} />}
            {layer === "mid" && <layout.Mid frame={0} />}
            {inLayer(layer)}
          </g>
        ))}
        {(["back", "mid", "front"] as const).map((layer) => (
          <g key={layer} transform={shifted(layer)}>
            {placed.map((prop, n) => (layout.slots[n].layer === layer ? <PropLabel key={n} prop={prop} box={labels[n]} at={-1} focus frame={0} fps={30} /> : null))}
          </g>
        ))}
        {/* The frame's margin, for the eye. */}
        <rect x={FRAME_MARGIN} y={FRAME_MARGIN} width={1920 - 2 * FRAME_MARGIN} height={1080 - 2 * FRAME_MARGIN} fill="none" stroke={C.accent} strokeWidth={2} strokeDasharray="12 10" />
      </svg>
    </div>
  );
};
