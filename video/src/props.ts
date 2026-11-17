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
export type Shot = CardShot | ImageShot;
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
