import data from "./settings.json";

// The closed catalog of settings and their props. settings.json is the single source: the pipeline
// reads the same file to describe the settings to the model and to check what it chose.
export type CatalogProp = { id: string; description: string; states: string[] };
export type CatalogSetting = { id: string; description: string; props: CatalogProp[] };
export type Catalog = {
  limits: { props_per_scene: number; label_chars: number };
  fallback: string;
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

export type PlacedProp = { id: string; state: string; label: string };

/** The props a scene names that its setting owns, up to the limit; an unknown state shows the first one. */
export const propsOf = (setting: CatalogSetting, named: { id: string; state: string; label: string }[] = []): PlacedProp[] =>
  named
    .flatMap((wanted) => {
      const prop = setting.props.find((candidate) => candidate.id === wanted.id);
      if (!prop) return [];
      const state = prop.states.find((candidate) => candidate === wanted.state) ?? prop.states[0];
      return [{ id: prop.id, state, label: typeof wanted.label === "string" ? wanted.label : "" }];
    })
    .slice(0, CATALOG.limits.props_per_scene);

/** The pose a scene names, if the catalog has it; otherwise the one its mood implies, or the first. */
export const poseOf = (name: string | undefined, mood: string) => {
  const known = (id: string | undefined) => CATALOG.poses.find((pose) => pose.id === id)?.id;
  return known(name) ?? known(CATALOG.pose_for_mood[mood]) ?? CATALOG.poses[0].id;
};
