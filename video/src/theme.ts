import { spring } from "remotion";

// The palette and font of the cards the pipeline drew before (pipeline/src/video_guide/maps.py).
export const COLORS = {
  background: "#fbf3e4",
  text: "#4a3a28",
  accent: "#e9a15b",
  cardAccent: "#a8591f",
  highlight: "#b5562f",
};
export const FONT = "Atkinson Hyperlegible";

// Each shot fades in over the one before it for this many frames.
export const FADE_FRAMES = 12;

/** How far a part has entered at this frame: 0 before `at`, then a spring up to 1. */
export const entered = (frame: number, at: number, fps: number, damping = 18) =>
  frame < at ? 0 : spring({ frame: frame - at, fps, config: { damping, mass: 0.8 } });
