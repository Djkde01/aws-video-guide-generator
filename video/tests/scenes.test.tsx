import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Character, Mood, Panel, Scene } from "../src/props";
import { CharacterView, SceneView } from "../src/scenes";

const FPS = 30;
const CHARACTERS: Character[] = ["female", "male", "robot"];
const MOODS: Mood[] = ["neutral", "puzzled", "focused", "happy"];
const empty: Omit<Panel, "kind"> = { title: "", items: [], lines: [], outcome: "success", text: "" };
const PANELS: Record<Panel["kind"], Panel> = {
  tasks: {
    ...empty,
    kind: "tasks",
    title: "Filtro de búsqueda",
    items: [
      { text: "Escribir la prueba", state: "done" },
      { text: "Normalizar los acentos", state: "failed" },
      { text: "Publicar el cambio", state: "pending" },
    ],
  },
  code: {
    ...empty,
    kind: "code",
    title: "busqueda.test.ts",
    lines: ["test('filtra', () => {", "  render(<Busqueda />)", "  escribir('Lucía')", "})"],
  },
  result: { ...empty, kind: "result", title: "Una prueba falla", outcome: "failure", text: "El filtro todavía no existe." },
  message: { ...empty, kind: "message", title: "Andrés", text: "¿Ya revisaste los criterios de aceptación?" },
  review: {
    ...empty,
    kind: "review",
    title: "No maneja acentos",
    text: "canción no encuentra cancion",
    lines: ["+ const q = normalizar(texto)"],
  },
};
const scene = (overrides: Partial<Scene> = {}): Scene => ({
  protagonist: "female",
  companion: "",
  mood: "neutral",
  panel: PANELS.tasks,
  ...overrides,
});
const textOf = (markup: string) => markup.replace(/<[^>]+>/g, " ").replace(/&#x27;/g, "'").replace(/&lt;/g, "<").replace(/&gt;/g, ">");
const wordsOf = (panel: Panel) =>
  [panel.title, panel.text, ...panel.lines, ...panel.items.map((item) => item.text)]
    .join(" ")
    .split(/\s+/)
    .filter(Boolean);
const character = (who: Character, mood: Mood, frame: number) =>
  renderToStaticMarkup(
    <svg>
      <CharacterView character={who} mood={mood} frame={frame} />
    </svg>,
  );

describe("CharacterView", () => {
  for (const who of CHARACTERS) {
    it(`draws the ${who} character in each of the four moods, each one different`, () => {
      const stills = MOODS.map((mood) => character(who, mood, 75));
      for (const [index, still] of stills.entries()) {
        expect(still).toContain(`data-character="${who}"`);
        expect(still).toContain(`data-mood="${MOODS[index]}"`);
      }
      const drawn = stills.map((still) => still.replace(/ data-mood="\w+"/, ""));
      expect(new Set(drawn).size).toBe(MOODS.length);
    });

    it(`keeps the ${who} character moving while it idles`, () => {
      for (const mood of MOODS) {
        expect(character(who, mood, 20)).not.toBe(character(who, mood, 50));
      }
    });
  }

  it("blinks the human characters now and then", () => {
    const eye = (markup: string) => Number(markup.match(/data-eye="left"[^>]*ry="([\d.]+)"/)?.[1]);
    for (const who of ["female", "male"] as const) {
      expect(eye(character(who, "neutral", 1))).toBeLessThan(eye(character(who, "neutral", 20)) / 2);
    }
  });
});

describe("SceneView", () => {
  it("spreads the panel's items across a long shot instead of showing them all in its first seconds", () => {
    const hidden = (markup: string, state: string) => new RegExp(`opacity:0"><div data-state="${state}"`).test(markup);
    const quick = renderToStaticMarkup(<SceneView scene={scene()} frame={100} fps={FPS} />);
    const spread = renderToStaticMarkup(<SceneView scene={scene()} frame={100} fps={FPS} frames={300} />);
    const late = renderToStaticMarkup(<SceneView scene={scene()} frame={280} fps={FPS} frames={300} />);
    const short = renderToStaticMarkup(<SceneView scene={scene()} frame={100} fps={FPS} frames={90} />);

    expect(hidden(quick, "pending")).toBe(false);
    expect(hidden(spread, "done")).toBe(false);
    expect(hidden(spread, "pending")).toBe(true);
    expect(hidden(late, "pending")).toBe(false);
    expect(hidden(short, "pending")).toBe(false);
  });

  for (const kind of Object.keys(PANELS) as Panel["kind"][]) {
    it(`types or pops in the text of a ${kind} panel, until all of it shows`, () => {
      const panel = PANELS[kind];
      const start = textOf(renderToStaticMarkup(<SceneView scene={scene({ panel })} frame={0} fps={FPS} />));
      const markup = renderToStaticMarkup(<SceneView scene={scene({ panel })} frame={600} fps={FPS} />);
      expect(markup).toContain(`data-panel="${kind}"`);
      const done = textOf(markup);
      for (const word of wordsOf(panel)) expect(done).toContain(word);
      expect(wordsOf(panel).some((word) => !start.includes(word))).toBe(true);
    });
  }

  it("marks each task as done, failed or pending", () => {
    const markup = renderToStaticMarkup(<SceneView scene={scene()} frame={600} fps={FPS} />);
    for (const state of ["done", "failed", "pending"]) expect(markup).toContain(`data-state="${state}"`);
  });

  it("shows a result as a success, a failure or a warning", () => {
    const stills = (["success", "failure", "warning"] as const).map((outcome) =>
      renderToStaticMarkup(<SceneView scene={scene({ panel: { ...PANELS.result, outcome } })} frame={600} fps={FPS} />),
    );
    for (const [index, outcome] of ["success", "failure", "warning"].entries()) {
      expect(stills[index]).toContain(`data-outcome="${outcome}"`);
    }
  });

  it("puts the human protagonist on screen, and at most one companion beside them", () => {
    const count = (markup: string) => markup.match(/data-character=/g)?.length ?? 0;
    const alone = renderToStaticMarkup(<SceneView scene={scene({ protagonist: "male" })} frame={30} fps={FPS} />);
    const withRobot = renderToStaticMarkup(<SceneView scene={scene({ companion: "robot" })} frame={30} fps={FPS} />);
    const withTeammate = renderToStaticMarkup(<SceneView scene={scene({ companion: "male" })} frame={30} fps={FPS} />);
    expect(count(alone)).toBe(1);
    expect(alone).toContain('data-character="male"');
    for (const [markup, companion] of [[withRobot, "robot"], [withTeammate, "male"]]) {
      expect(count(markup)).toBe(2);
      expect(markup).toContain('data-character="female"');
      expect(markup).toContain(`data-character="${companion}"`);
    }
  });
});
