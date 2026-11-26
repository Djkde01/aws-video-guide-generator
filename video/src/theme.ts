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

// The vector scenes' palette: the desk room's colors, shared by every setting and prop.
export const SCENE_COLORS = {
  wall: "#f6e6cc",
  desk: "#d9a066",
  deskEdge: "#b97f48",
  laptop: "#5b4a3a",
  panel: "#fffaf1",
  ink: COLORS.text,
  accent: COLORS.cardAccent,
  soft: COLORS.accent,
  red: "#c0392b",
  green: "#2e8b57",
  amber: "#d68910",
  warnBack: "#fdebd0",
  // Added for the settings beyond the desk.
  steel: "#8c9a99",
  steelDark: "#5f6d6c",
  glass: "#e3eef0",
  water: "#5dade2",
  ice: "#bfe3ee",
  leaf: "#6a9f4b",
  soil: "#9a6b43",
  sky: "#d4e9ee",
  board: "#3f5e4b",
  brick: COLORS.highlight,
};

// Each shot fades in over the one before it for this many frames.
export const FADE_FRAMES = 12;

/** How far a part has entered at this frame: 0 before `at`, then a spring up to 1. */
export const entered = (frame: number, at: number, fps: number, damping = 18) =>
  frame < at ? 0 : spring({ frame: frame - at, fps, config: { damping, mass: 0.8 } });
