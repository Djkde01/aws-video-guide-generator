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
// companion is "" when the protagonist is alone, so two characters at most share the screen.
export type Scene = { protagonist: "female" | "male"; companion: Character | ""; mood: Mood; panel: Panel };
export type SceneShot = { kind: "scene"; from: number; frames: number; scene: Scene };
export type Shot = CardShot | ImageShot | SceneShot;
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
