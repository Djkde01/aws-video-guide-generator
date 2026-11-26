import { layoutOf, type Layer, type Slot } from "./backdrops";
import { poseOf, propsOf, type CatalogSetting, type PlacedProp } from "./catalog";
import { drawingOf } from "./drawings";
import { outfitOf, Person, Robot, type Outfit, type Pose } from "./figures";
import type { Mood, Scene } from "./props";
import { entered, FONT, SCENE_COLORS as C } from "./theme";

// A scene staged in its setting: the camera eases in and across over the shot, the back layer moving
// least and the front most; the figure stands in the middle layer; the props arrive one after another,
// in the order the scene lists them, through the first half of the shot, each in a slot that holds it.
const PAN = 70;
const ZOOM = 0.04;
const PARALLAX: Record<Layer, number> = { back: 0.3, mid: 0.65, front: 1 };
// Without the shot's length (a still or a test), the camera and the props use this one.
const LENGTH = 180;
const FIRST_AT = 6;
const ARRIVE_WITHIN = 0.45;
// A walking figure crosses this far over the shot.
const WALK = [-90, 50];
const LABEL = { size: 34, perChar: 19, pad: 44, height: 56 };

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

const Label = ({ text, x, y, opacity }: { text: string; x: number; y: number; opacity: number }) => {
  const width = text.length * LABEL.perChar + LABEL.pad;
  // Keep the tag inside the frame even when its prop stands near an edge.
  const left = Math.min(Math.max(x - width / 2, 40), 1860 - width) - x;
  return (
    <g opacity={opacity} transform={`translate(0 ${y})`}>
      <rect x={left} y={-LABEL.height} width={width} height={LABEL.height} rx="16" fill={C.panel} stroke={C.deskEdge} strokeWidth="4" />
      <text x={left + width / 2} y={-17} textAnchor="middle" fontFamily={FONT} fontWeight="700" fontSize={LABEL.size} fill={C.ink}>
        {text}
      </text>
    </g>
  );
};

const PropView = ({ prop, slot, at, frame, fps }: { prop: PlacedProp; slot: Slot; at: number; frame: number; fps: number }) => {
  const drawing = drawingOf(prop.id);
  if (!drawing) return null;
  const { Drawn, top } = drawing;
  const enter = entered(frame, at, fps, 12);
  return (
    <g data-prop={prop.id} data-state={prop.state} transform={`translate(${slot.x} ${slot.y})`}>
      <g transform={`scale(${slot.scale * enter})`}>
        <Drawn state={prop.state} frame={frame} />
      </g>
      {prop.label && <Label text={prop.label} x={slot.x} y={-top * slot.scale - 18} opacity={Math.min(1, entered(frame, at + 8, fps, 12))} />}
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
    <g transform="scale(0.88)">
      <Person who={who} mood={mood} pose={pose === "hold" ? "present" : "hold"} outfit={outfit} frame={frame + 37} />
    </g>
  );
};

/** A scene in its setting: backdrop, figures and props, under a slow camera move. */
export const StageView = ({ scene, setting, frame, fps, frames }: { scene: Scene; setting: CatalogSetting; frame: number; fps: number; frames?: number }) => {
  const layout = layoutOf(setting.id);
  const placed = propsOf(setting, scene.props);
  const length = frames ?? LENGTH;
  const t = smooth(Math.min(1, Math.max(0, frame / length)));
  const pose = poseOf(scene.pose, scene.mood) as Pose;
  const outfit = outfitOf(setting.id);
  const gap = Math.max(14, Math.floor((length * ARRIVE_WITHIN) / Math.max(1, placed.length)));
  const walk = pose === "walk" ? WALK[0] + (WALK[1] - WALK[0]) * t : 0;
  const who = scene.protagonist === "male" ? "male" : "female";
  const slots = slotsFor(placed, layout.slots);
  const inLayer = (layer: Layer) =>
    placed.map((prop, index) =>
      slots[index].layer === layer ? <PropView key={index} prop={prop} slot={slots[index]} at={FIRST_AT + index * gap} frame={frame} fps={fps} /> : null,
    );
  const shifted = (layer: Layer) => `translate(${-t * PAN * PARALLAX[layer]} 0)`;
  return (
    <div data-setting={setting.id} style={{ position: "relative", width: 1920, height: 1080, overflow: "hidden", fontFamily: FONT, color: C.ink }}>
      <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{ position: "absolute", left: 0, top: 0 }}>
        <g transform={`translate(960 540) scale(${1 + t * ZOOM}) translate(-960 -540)`}>
          <g transform={shifted("back")}>
            <layout.Back frame={frame} />
            {inLayer("back")}
          </g>
          <g transform={shifted("mid")}>
            <layout.Mid frame={frame} />
            {inLayer("mid")}
            {scene.companion && (
              <g transform={`translate(${layout.figure.x - 290} ${layout.figure.y - 10})`}>
                <Companion who={scene.companion} mood={scene.mood} pose={pose} outfit={outfit} frame={frame} />
              </g>
            )}
            <g transform={`translate(${layout.figure.x + walk} ${layout.figure.y})`}>
              <Person who={who} mood={scene.mood} pose={pose} outfit={outfit} frame={frame} />
            </g>
          </g>
          <g transform={shifted("front")}>{inLayer("front")}</g>
        </g>
      </svg>
    </div>
  );
};
