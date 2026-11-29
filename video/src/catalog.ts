import data from "./settings.json";

// The closed catalog of settings and their props. settings.json is the single source: the pipeline
// reads the same file to describe the settings to the model and to check what it chose.
// placement says what holds a prop (one of placements; none or an unknown one is the first, floor),
// so the stage can put it in a place that fits it rather than by its order in the scene.
export type CatalogProp = { id: string; description: string; states: string[]; placement?: string; state_descriptions?: Partial<Record<string, string>> };
export type CatalogSetting = { id: string; description: string; props: CatalogProp[] };
export type Catalog = {
  limits: { props_per_scene: number; label_chars: number };
  fallback: string;
  // The people a scene can draw as its protagonist; the pipeline's Plan stage picks one per video.
  protagonists: string[];
  placements: string[];
  poses: { id: string; description: string }[];
  pose_for_mood: Record<string, string>;
  settings: CatalogSetting[];
};

export const CATALOG: Catalog = data;

const FALLBACK = CATALOG.settings.find((setting) => setting.id === CATALOG.fallback)!;

/**
 * The setting a name selects. A name only ever compares against catalog ids, so a model-written name
 * never reaches a lookup that could resolve outside the catalog. No name keeps the office, as every
 * scene was drawn before settings existed; an unknown one draws the fallback.
 */
export const settingOf = (name: string | undefined) =>
  CATALOG.settings.find((setting) => setting.id === (name ?? "office")) ?? FALLBACK;

export type PlacedProp = { id: string; state: string; label: string; placement: string };

/** Where a prop belongs: its placement if the catalog knows it, otherwise the first one. */
export const placementOf = (prop: CatalogProp) => CATALOG.placements.find((placement) => placement === prop.placement) ?? CATALOG.placements[0];

/**
 * The props a scene names that its setting owns, each once, up to the limit; an unknown state shows the first one.
 * The id, state and placement are the catalog's own strings, found by comparing, never the scene's;
 * a label is only ever drawn as text.
 */
export const propsOf = (setting: CatalogSetting, named: { id: string; state: string; label: string }[] = []): PlacedProp[] =>
  named
    .flatMap((wanted) => {
      const prop = setting.props.find((candidate) => candidate.id === wanted.id);
      if (!prop) return [];
      const state = prop.states.find((candidate) => candidate === wanted.state) ?? prop.states[0];
      // The pipeline cuts a label at a word; this only keeps any other from running off the frame.
      const label = typeof wanted.label === "string" ? wanted.label.slice(0, CATALOG.limits.label_chars) : "";
      return [{ id: prop.id, state, label, placement: placementOf(prop) }];
    })
    // A prop is one thing on screen: a scene naming it twice shows it once, as first named.
    .filter((prop, n, all) => all.findIndex((other) => other.id === prop.id) === n)
    .slice(0, CATALOG.limits.props_per_scene);

/** The pose a scene names, if the catalog has it; otherwise the one its mood implies, or the first. */
export const poseOf = (name: string | undefined, mood: string) => {
  const known = (id: string | undefined) => CATALOG.poses.find((pose) => pose.id === id)?.id;
  return known(name) ?? known(CATALOG.pose_for_mood[mood]) ?? CATALOG.poses[0].id;
};
