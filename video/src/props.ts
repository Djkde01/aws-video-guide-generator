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
export type ImageShot = { kind: "image"; from: number; frames: number; image: string; zoom: boolean };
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
export type Shot = CardShot | ImageShot | MapShot;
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
