import { staticFile } from "remotion";

// The render props the pipeline writes (pipeline/src/video_guide/render_props.py).
export type Card = {
  template: "statement" | "hierarchy" | "sections" | "number" | "comparison" | "quote";
  title: string;
  subtitle: string;
  text: string;
  bullets: string[];
  sections: { heading: string; text: string }[];
  numbers: { value: string; label: string }[];
  source: string;
};

export type CardShot = { kind: "card"; from: number; frames: number; card: Card; reveals: number[] };
// A vector scene: the protagonist at the desk, an optional companion, and one panel.
export type Character = "female" | "male" | "robot";
export type Mood = "neutral" | "puzzled" | "focused" | "happy";
export type Panel = {
  kind: "tasks" | "code" | "result" | "message" | "review";
  title: string;
  items: { text: string; state: "done" | "failed" | "pending" }[];
  lines: string[];
  outcome: "success" | "failure" | "warning";
  text: string;
};
// One prop of the scene's setting (src/settings.json), in one of its states, with a label ("" for none).
export type SceneProp = { id: string; state: string; label: string };
// companion is "" when the protagonist is alone, so two characters at most share the screen.
// setting names a place in src/settings.json; a scene without one is the office, as before settings
// existed. Only the office draws a panel; with no panel, the setting stages the scene's props around a
// standing figure in a pose from the catalog (pose; none or an unknown one follows the mood). repeats is
// true when the script found it shows the props and states of the scene before; the stage then still
// draws it differently from that scene (stage.tsx).
export type Scene = {
  protagonist: "female" | "male";
  companion: Character | "";
  mood: Mood;
  panel?: Panel | null;
  setting?: string;
  props?: SceneProp[];
  pose?: string;
  repeats?: boolean;
};
export type SceneShot = { kind: "scene"; from: number; frames: number; scene: Scene };
// A concept map, steps or a table, as the script wrote it. A stage reveals nodes, or table rows.
export type Visual = {
  kind: "graph" | "steps" | "table";
  nodes: { id: string; label: string; stage: number }[];
  edges: { source: string; target: string }[];
  columns: string[];
  rows: { cells: string[]; stage: number }[];
};
// Graphviz's layout of a graph on the frame, in pixels. A line sits on its baseline center.
export type TextLine = { x: number; y: number; text: string; size: number };
export type MapLayout = {
  nodes: { x: number; y: number; width: number; height: number; lines: TextLine[] }[];
  edges: { source: number; target: number; path: number[][]; arrow: number[][] }[];
  caption: TextLine[];
};
export type MapShot = {
  kind: "map";
  from: number;
  frames: number;
  map: Visual;
  caption: string;
  layout: MapLayout | null;
  reveals: number[];
  highlights: { at: number; part: number }[];
};
// One scene per pulse: the setting's backdrop (with an optional figure and props) and one to three
// panels on it, by a fixed layout (composed.tsx). A panel holds a card or a map; with more than one,
// each comes into focus in turn, at focusAt (frames from the shot's start) or evenly spread.
export type ComposedLayout = "band-top" | "band-bottom" | "panel-left" | "panel-right" | "columns-2" | "full" | "bands-2" | "columns-3";
export type ComposedPanel =
  | { card: Card; reveals: number[]; focusAt?: number }
  | { map: Visual; caption: string; layout: MapLayout | null; reveals: number[]; highlights: MapShot["highlights"]; focusAt?: number };
export type ComposedShot = { kind: "composed"; from: number; frames: number; layout: ComposedLayout; setting: string; scene?: Scene | null; panels: ComposedPanel[] };
export type Shot = CardShot | SceneShot | MapShot | ComposedShot;
export type AudioSlot = { src: string; from: number; frames: number };

export type RenderProps = {
  fps: number;
  width: number;
  height: number;
  durationInFrames: number;
  shots: Shot[];
  audio: AudioSlot[];
};

// The composition takes its size and length from the props, never from a fixed value.
export const metadataOf = (props: RenderProps) => ({
  durationInFrames: props.durationInFrames,
  fps: props.fps,
  width: props.width,
  height: props.height,
});

// A URL plays as it is; anything else is a file in the bundle's public folder.
export const assetSrc = (src: string) => (/^https?:\/\//.test(src) ? src : staticFile(src));
