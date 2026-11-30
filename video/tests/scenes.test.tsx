import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import motionFixture from "../fixtures/motion.props.json";
import settingsFixture from "../fixtures/settings.props.json";
import type { Character, Mood, Panel, RenderProps, Scene, SceneProp, SceneShot } from "../src/props";
import { CharacterView, SceneView } from "../src/scenes";
import { layoutOf, type Slot } from "../src/backdrops";
import { driftOf, stagesOf, travelOf } from "../src/stage";
import { CATALOG, placementOf } from "../src/catalog";
import { drawingOf } from "../src/drawings";
import { LOOKS, outfitOf, Person, POSES, reachOf, type Pose } from "../src/figures";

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

  it("draws a scene recorded before settings existed exactly as the office setting with its panel", () => {
    const before = renderToStaticMarkup(<SceneView scene={scene()} frame={45} fps={FPS} />);
    expect(before).toContain('data-setting="office"');
    expect(before).toContain('data-panel="tasks"');
    expect(renderToStaticMarkup(<SceneView scene={scene({ setting: "office" })} frame={45} fps={FPS} />)).toBe(before);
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

// A scene in a setting, with no panel, showing these props.
const placed = (setting: string, props: SceneProp[], overrides: Partial<Scene> = {}): Scene =>
  scene({ setting, props, panel: null, ...overrides });
const drawn = (value: Scene, frame = 90) => renderToStaticMarkup(<SceneView scene={value} frame={frame} fps={FPS} />);
const propsOf = (markup: string) => [...markup.matchAll(/data-prop="([^"]+)" data-state="([^"]+)"/g)].map((match) => `${match[1]}:${match[2]}`);

// Where each prop of a scene is drawn, by its id.
const placesOfMarkup = (markup: string) =>
  Object.fromEntries([...markup.matchAll(/data-prop="([^"]+)" data-state="[^"]+" transform="translate\(([-\d.]+) ([-\d.]+)\)"/g)].map((m) => [m[1], `${m[2]} ${m[3]}`]));

// A prop's box where a place holds it: drawings keep within 280 wide and their top.
type Box = { x: number; y: number; width: number; height: number };
const meets = (a: Box, b: Box) => a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
const grow = (box: Box, by: number) => ({ x: box.x - by, y: box.y - by, width: box.width + 2 * by, height: box.height + 2 * by });
const boxOf = (slot: { x: number; y: number; scale: number }, top: number): Box => ({ x: slot.x - 140 * slot.scale, y: slot.y - top * slot.scale, width: 280 * slot.scale, height: top * slot.scale });

describe("settings", () => {
  // The pipeline offers the model these lists from the same file, so each id must draw as itself.
  it("draws every protagonist the catalog offers, and only the people it has looks for", () => {
    expect(CATALOG.protagonists).toEqual(Object.keys(LOOKS));
    for (const who of CATALOG.protagonists) {
      expect(drawn(placed("generic", [], { protagonist: who as Scene["protagonist"] }))).toContain(`data-character="${who}"`);
    }
  });

  it("gives every prop a placement from the catalog's closed list, floor when it names none", () => {
    expect(CATALOG.placements[0]).toBe("floor");
    for (const prop of CATALOG.settings.flatMap((setting) => setting.props)) {
      expect(CATALOG.placements).toContain(prop.placement);
      expect(placementOf(prop)).toBe(prop.placement);
    }
    expect(placementOf({ id: "x", description: "", states: [] })).toBe("floor");
    expect(placementOf({ id: "x", description: "", states: [], placement: "ceiling" })).toBe("floor");
  });

  it("lists about five settings plus the generic one, each with about five props in three states or more", () => {
    const ids = CATALOG.settings.map((setting) => setting.id);
    expect(ids).toContain("generic");
    expect(ids).toContain("office");
    expect(ids.length).toBeGreaterThanOrEqual(5);
    const propIds = CATALOG.settings.flatMap((setting) => setting.props.map((prop) => prop.id));
    expect(new Set([...ids, ...propIds]).size).toBe(ids.length + propIds.length);
    for (const setting of CATALOG.settings) {
      expect(setting.description.length).toBeGreaterThan(20);
      expect(setting.props.length).toBeGreaterThanOrEqual(4);
      for (const prop of setting.props) {
        expect(prop.id).toMatch(/^[a-z][a-z_]*$/);
        expect(prop.description.length).toBeGreaterThan(10);
        expect(prop.states.length).toBeGreaterThanOrEqual(3);
      }
    }
  });

  for (const setting of CATALOG.settings) {
    it(`draws the ${setting.id} setting with the figure, a companion and each of its props in each state`, () => {
      const bare = drawn(placed(setting.id, []));
      expect(bare).toContain(`data-setting="${setting.id}"`);
      expect(bare).toContain('data-character="female"');
      expect(bare).not.toContain("data-panel");
      expect(propsOf(bare)).toEqual([]);
      expect(drawn(placed(setting.id, [], { companion: "robot" }))).toContain('data-character="robot"');

      for (const prop of setting.props) {
        const stills = prop.states.map((state) => drawn(placed(setting.id, [{ id: prop.id, state, label: `Etiqueta ${prop.id}` }])));
        for (const [index, still] of stills.entries()) {
          expect(propsOf(still)).toEqual([`${prop.id}:${prop.states[index]}`]);
          expect(textOf(still)).toContain(`Etiqueta ${prop.id}`);
        }
        // Every state draws differently from every other one.
        const pictures = stills.map((still) => still.replace(/ data-state="\w+"/g, ""));
        expect(new Set(pictures).size, prop.id).toBe(prop.states.length);
      }
    });
  }

  it("gives every setting its own backdrop", () => {
    const backdrops = CATALOG.settings.map((setting) => drawn(placed(setting.id, [])).replace(/ data-setting="\w+"/, ""));
    expect(new Set(backdrops).size).toBe(CATALOG.settings.length);
  });

  it("lays out at most the catalog's limit of props, the first ones the scene names", () => {
    const lab = CATALOG.settings.find((setting) => setting.id === "lab")!;
    const all = lab.props.map((prop) => ({ id: prop.id, state: prop.states[1], label: "" }));
    // Drawn back to front, so in the order of their layers rather than of the list.
    expect(propsOf(drawn(placed("lab", all))).sort()).toEqual(all.slice(0, CATALOG.limits.props_per_scene).map((prop) => `${prop.id}:${prop.state}`).sort());
  });

  // Where each prop of a scene is drawn, by its id.
  const placesOf = (markup: string) =>
    Object.fromEntries([...markup.matchAll(/data-prop="([^"]+)" data-state="[^"]+" transform="translate\(([-\d.]+) ([-\d.]+)\)"/g)].map((m) => [m[1], `${m[2]} ${m[3]}`]));
  const placeOf = (slot: Slot) => `${slot.x} ${slot.y}`;

  it("gives every setting enough places of each kind for a full scene of that kind", () => {
    for (const setting of CATALOG.settings) {
      const { slots } = layoutOf(setting.id);
      expect(slots.length).toBeGreaterThanOrEqual(CATALOG.limits.props_per_scene);
      for (const slot of slots) {
        expect(slot.holds.length).toBeGreaterThan(0);
        for (const placement of slot.holds) expect(CATALOG.placements).toContain(placement);
      }
      for (const kind of CATALOG.placements) {
        const props = setting.props.filter((prop) => placementOf(prop) === kind).length;
        const places = slots.filter((slot) => slot.holds.includes(kind)).length;
        expect(places, `${setting.id} ${kind}`).toBeGreaterThanOrEqual(Math.min(props, CATALOG.limits.props_per_scene));
      }
    }
  });

  it("draws each prop at its one size in every place of every setting, and stands floor props on the floor in front", () => {
    // The sizes the props had at ef9c721, by what holds them: never shrunk to make room.
    const SIZE: Record<string, number> = { surface: 0.8, floor: 0.9, wall: 0.55 };
    for (const setting of CATALOG.settings) {
      const layout = layoutOf(setting.id);
      for (const slot of layout.slots) {
        for (const kind of slot.holds) expect(slot.scale, `${setting.id} ${kind}@${slot.x}`).toBe(SIZE[kind]);
        if (!slot.holds.includes("floor")) continue;
        // On the floor band, at or in front of where the figure stands, never pushed back to the wall.
        expect(slot.layer, `${setting.id} floor@${slot.x}`).toBe("front");
        expect(slot.y, `${setting.id} floor@${slot.x}`).toBeGreaterThanOrEqual(layout.figure.y);
        expect(slot.y, `${setting.id} floor@${slot.x}`).toBeLessThanOrEqual(1080);
      }
      // Rendered: every prop, three at a time, wherever it lands, at its size.
      for (let first = 0; first < setting.props.length; first += 1) {
        const three = [0, 1, 2].map((n) => setting.props[(first + n) % setting.props.length]);
        const markup = drawn(placed(setting.id, three.map((prop) => ({ id: prop.id, state: prop.states[0], label: "" }))), 90);
        for (const [, id, scale] of markup.matchAll(/data-(?:prop|leaving)="([^"]+)"[^>]*><g [^>]*><g transform="scale\(([\d.]+)\)"/g)) {
          const prop = setting.props.find((p) => p.id === id)!;
          expect(Number(scale), `${setting.id} ${id}`).toBe(SIZE[placementOf(prop)]);
        }
      }
    }
  });

  it("keeps every place clear of every other, and of the furniture, along the whole way a prop comes in or leaves", () => {
    for (const setting of CATALOG.settings) {
      const { slots, surfaces } = layoutOf(setting.id);
      const fitting = (slot: Slot) => setting.props.filter((prop) => slot.holds.includes(placementOf(prop)));
      for (const [i, a] of slots.entries()) {
        for (const prop of fitting(a)) {
          const box = boxOf(a, drawingOf(prop.id)!.top);
          for (const surface of surfaces) expect(meets(box, surface), `${setting.id} ${prop.id} on furniture`).toBe(false);
        }
        for (const b of slots.slice(i + 1)) {
          // Layers drift apart a little under the camera, so places in different layers keep a gap.
          const gap = a.layer === b.layer ? 0 : 30;
          for (const one of fitting(a)) {
            for (const other of fitting(b)) {
              const path = grow(travelOf(a, placementOf(one), drawingOf(one.id)!.top), gap);
              expect(meets(path, travelOf(b, placementOf(other), drawingOf(other.id)!.top)), `${setting.id} ${one.id}@${a.x} ${other.id}@${b.x}`).toBe(false);
            }
          }
        }
      }
    }
  });

  it("puts a prop in the first slot that holds its placement, whatever its place in the list", () => {
    for (const setting of CATALOG.settings) {
      const { slots } = layoutOf(setting.id);
      for (const prop of setting.props) {
        const fitting = slots.find((slot) => slot.holds.includes(placementOf(prop))) ?? slots[0];
        const markup = drawn(placed(setting.id, [{ id: prop.id, state: prop.states[0], label: "" }]));
        expect(placesOf(markup)[prop.id], `${setting.id} ${prop.id}`).toBe(placeOf(fitting));
      }
    }
    // In the lab a tank stands on the floor and a coil on the bench, in either order.
    const lab = layoutOf("lab").slots;
    const floor = lab.find((slot) => slot.holds.includes("floor"))!;
    const bench = lab.find((slot) => slot.holds.includes("surface"))!;
    for (const order of [["dewar", "coil"], ["coil", "dewar"]]) {
      const places = placesOf(drawn(placed("lab", order.map((id) => ({ id, state: "on", label: "" })))));
      expect(places).toEqual({ dewar: placeOf(floor), coil: placeOf(bench) });
    }
  });

  it("hangs the clock on the generic room's wall, and gives any three props three places, never dropping one", () => {
    const generic = layoutOf("generic").slots;
    const places = placesOf(drawn(placed("generic", ["clock", "lamp"].map((id) => ({ id, state: "on", label: "" })))));
    expect(generic.filter((slot) => slot.holds.includes("surface")).map(placeOf)).toContain(places.lamp);
    expect(places.clock).toBe(placeOf(generic.find((slot) => slot.holds.includes("wall"))!));
    for (const setting of CATALOG.settings) {
      const ids = setting.props.map((prop) => prop.id);
      for (const [a, b, c] of ids.flatMap((a, i) => ids.slice(i + 1).flatMap((b, j) => ids.slice(i + j + 2).map((c) => [a, b, c])))) {
        const shown = placesOf(drawn(placed(setting.id, [a, b, c].map((id) => ({ id, state: "", label: "" })))));
        expect(Object.keys(shown).sort(), `${setting.id} ${a} ${b} ${c}`).toEqual([a, b, c].sort());
        expect(new Set(Object.values(shown)).size).toBe(3);
      }
    }
  });

  it("pops the props in as the shot starts, from the frame alone", () => {
    const value = placed("lab", [{ id: "coil", state: "on", label: "" }]);
    expect(drawn(value, 0)).not.toBe(drawn(value, 90));
    expect(drawn(value, 90)).toBe(drawn(value, 90));
  });

  it("draws the generic setting for an unknown setting, and skips unknown props, without failing", () => {
    for (const name of ["spaceship", "", "__proto__", "constructor", "../office", "url(x)"]) {
      const markup = drawn(placed(name, [{ id: "box", state: "open", label: "" }]));
      expect(markup).toContain('data-setting="generic"');
      expect(markup).toContain('data-character="female"');
      expect(propsOf(markup)).toEqual(["box:open"]);
    }
    const odd = ["laser", "__proto__", "constructor", "toString", "computer", ""].map((id) => ({ id, state: "on", label: "Nada" }));
    const markup = drawn(placed("lab", [...odd, { id: "flask", state: "boiling", label: "" }]));
    expect(markup).toContain('data-setting="lab"');
    expect(propsOf(markup)).toEqual(["flask:empty"]);
    expect(textOf(markup)).not.toContain("Nada");
  });

  it("draws hostile states as the prop's first state, and a label only as text within its limit", () => {
    for (const state of ["__proto__", "constructor", "toString", "../x", "https://example.com/x.svg"]) {
      expect(propsOf(drawn(placed("lab", [{ id: "coil", state, label: "" }])))).toEqual(["coil:off"]);
    }
    const hostile = `<img src=x onerror=alert(1)> ${"a".repeat(470)}`;
    const markup = drawn(placed("lab", [{ id: "coil", state: "on", label: hostile }]));
    expect(markup).not.toContain("<img");
    expect(markup).toContain("&lt;img src=x");
    expect(textOf(markup)).not.toContain(hostile.slice(0, CATALOG.limits.label_chars + 1));
    for (const label of [undefined, 3, { toString: "x" }] as unknown as string[]) {
      expect(propsOf(drawn(placed("lab", [{ id: "coil", state: "on", label }])))).toEqual(["coil:on"]);
    }
  });

  it("ignores a panel outside the office, and draws the office's props when it has no panel", () => {
    expect(drawn(scene({ setting: "clinic" }))).not.toContain("data-panel");
    const office = drawn(placed("office", [{ id: "computer", state: "on", label: "" }]));
    expect(office).not.toContain("data-panel");
    expect(propsOf(office)).toEqual(["computer:on"]);
  });

  it("draws every scene shot the pipeline records, in its setting, with each of its props", () => {
    const recorded = JSON.parse(readFileSync(new URL("../../pipeline/tests/fixtures/script_cycles.props.json", import.meta.url), "utf8")) as RenderProps;
    const shots = recorded.shots.filter((shot): shot is SceneShot => shot.kind === "scene");
    expect(shots.length).toBeGreaterThan(0);
    for (const { scene: value } of shots) {
      const markup = drawn(value);
      expect(markup).toContain(`data-setting="${value.setting}"`);
      expect(markup).toContain(`data-character="${value.protagonist}"`);
      // Drawn back to front, so in the order of their layers rather than of the list.
      expect(propsOf(markup).sort()).toEqual(value.props!.map((prop) => `${prop.id}:${prop.state}`).sort());
      for (const prop of value.props!) expect(textOf(markup)).toContain(prop.label);
    }
  });

  it("records one scene per setting in the settings fixture, and draws each one", () => {
    const shots = (settingsFixture as RenderProps).shots.filter((shot): shot is SceneShot => shot.kind === "scene");
    expect(shots.map((shot) => shot.scene.setting)).toEqual(CATALOG.settings.map((setting) => setting.id));
    for (const shot of shots) {
      const markup = drawn(shot.scene);
      expect(markup).toContain(`data-setting="${shot.scene.setting}"`);
      expect(propsOf(markup).length).toBe(shot.scene.props?.length);
    }
  });

  it("stands a full figure in every setting, with no table across the frame, and a work surface only in the office and the lab", () => {
    for (const setting of CATALOG.settings) {
      const markup = drawn(placed(setting.id, []));
      expect(markup).toContain("data-pose=");
      expect(markup).not.toContain('width="1920" height="18"');
      expect(markup.includes("data-surface=")).toBe(["office", "lab"].includes(setting.id));
    }
  });

  // Where a point of an element drawn in the markup lands, through every transform around it.
  const transformed = (markup: string, marker: RegExp) => {
    type M = [number, number, number, number, number, number];
    const times = ([a, b, c, d, e, f]: M, [g, h, i, j, k, l]: M): M => [a * g + c * h, b * g + d * h, a * i + c * j, b * i + d * j, a * k + c * l + e, b * k + d * l + f];
    const parse = (value = "") =>
      [...value.matchAll(/(translate|scale|rotate)\(([^)]*)\)/g)].reduce<M>((m, [, kind, args]) => {
        const [x, y, z] = args.trim().split(/[\s,]+/).map(Number);
        if (kind === "translate") return times(m, [1, 0, 0, 1, x, y ?? 0]);
        if (kind === "scale") return times(m, [x, 0, 0, y ?? x, 0, 0]);
        const r = (x * Math.PI) / 180;
        const [cx, cy] = [y ?? 0, z ?? 0];
        return times(times(times(m, [1, 0, 0, 1, cx, cy]), [Math.cos(r), Math.sin(r), -Math.sin(r), Math.cos(r), 0, 0]), [1, 0, 0, 1, -cx, -cy]);
      }, [1, 0, 0, 1, 0, 0]);
    const stack: M[] = [[1, 0, 0, 1, 0, 0]];
    const points: [number, number][] = [];
    let inside = 0;
    for (const [, close, tag, attrs, self] of markup.matchAll(/<(\/?)(\w+)([^>]*?)(\/?)>/g)) {
      if (tag !== "g" && !(inside && !close && (tag === "ellipse" || tag === "circle"))) continue;
      if (tag === "g" && close) {
        stack.pop();
        if (inside) inside -= 1;
        continue;
      }
      const m = times(stack.at(-1)!, parse(attrs.match(/transform="([^"]*)"/)?.[1]));
      if (tag === "g") {
        if (!self) stack.push(m);
        if (inside || marker.test(attrs)) inside += self ? 0 : 1;
        continue;
      }
      const num = (name: string) => Number(attrs.match(new RegExp(` ${name}="([-\\d.]+)"`))?.[1] ?? 0);
      const stroke = num("stroke-width") / 2;
      const [rx, ry] = tag === "circle" ? [num("r"), num("r")] : [num("rx"), num("ry")];
      for (let a = 0; a < 360; a += 10) {
        const [x, y] = [num("cx") + (rx + stroke) * Math.cos((a * Math.PI) / 180), num("cy") + (ry + stroke) * Math.sin((a * Math.PI) / 180)];
        points.push([m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]]);
      }
    }
    return points;
  };

  it("keeps a puzzled person's question bubble inside its reach, in every pose, facing either way", () => {
    for (const pose of POSES) {
      for (const facing of [1, -1] as const) {
        const reach = reachOf(pose, "puzzled");
        const [left, right] = facing > 0 ? [reach.left, reach.right] : [-reach.right, -reach.left];
        for (const frame of [0, 20, 33, 47, 60, 80, 95, 120, 160]) {
          const markup = renderToStaticMarkup(
            <svg>
              <Person who="female" mood="puzzled" pose={pose} outfit={outfitOf("generic")} frame={frame} facing={facing} />
            </svg>,
          );
          const points = transformed(markup, /data-wonder/);
          expect(points.length, `${pose} ${facing} frame ${frame}`).toBeGreaterThan(0);
          for (const [x, y] of points) {
            const here = `${pose} facing ${facing} frame ${frame} bubble at ${x.toFixed(1)} ${y.toFixed(1)}`;
            expect(x, here).toBeGreaterThanOrEqual(left);
            expect(x, here).toBeLessThanOrEqual(right);
            expect(y, here).toBeGreaterThanOrEqual(reach.top);
          }
        }
      }
    }
  });

  it("dresses the figure for each setting, and draws more than one person in each", () => {
    const dressed = CATALOG.settings.map((setting) =>
      renderToStaticMarkup(
        <svg>
          <Person who="female" mood="neutral" pose="present" outfit={outfitOf(setting.id)} frame={30} />
        </svg>,
      ),
    );
    expect(new Set(dressed).size).toBe(CATALOG.settings.length);
    for (const setting of CATALOG.settings) {
      const female = drawn(placed(setting.id, []));
      const male = drawn(placed(setting.id, [], { protagonist: "male" }));
      expect(female).toContain('data-character="female"');
      expect(male).toContain('data-character="male"');
      const human = drawn(placed(setting.id, [], { companion: "male" }));
      expect(human.match(/data-character=/g)?.length).toBe(2);
    }
  });

  it("takes a pose from the catalog, or the mood's own, and falls back from an unknown one", () => {
    expect(CATALOG.poses.map((pose) => pose.id)).toEqual([...POSES]);
    const poseOfMarkup = (markup: string) => markup.match(/data-pose="(\w+)"/)?.[1];
    for (const pose of POSES) expect(poseOfMarkup(drawn(placed("site", [], { pose })))).toBe(pose);
    for (const mood of MOODS) {
      for (const pose of [undefined, "dance", "__proto__", "constructor"]) {
        expect(poseOfMarkup(drawn(placed("lab", [], { mood, pose })))).toBe(CATALOG.pose_for_mood[mood]);
      }
    }
    const stills = POSES.map((pose) => drawn(placed("site", [], { pose })).replace(/ data-pose="\w+"/, ""));
    expect(new Set(stills).size).toBe(POSES.length);
  });

  it("moves every prop in at least one of its states while it is on screen", () => {
    for (const prop of CATALOG.settings.flatMap((setting) => setting.props)) {
      const { Drawn } = drawingOf(prop.id)!;
      const at = (state: string, frame: number) =>
        renderToStaticMarkup(
          <svg>
            <Drawn state={state} frame={frame} />
          </svg>,
        );
      expect(prop.states.some((state) => at(state, 40) !== at(state, 47)), prop.id).toBe(true);
      // The states past the first two show a consequence, and each of them moves.
      for (const state of prop.states.slice(2)) expect(at(state, 40), `${prop.id} ${state}`).not.toBe(at(state, 47));
    }
  });

  it("brings the props in one after another across a long shot, and drifts the camera over it", () => {
    const value = placed("lab", ["coil", "dewar", "flask"].map((id) => ({ id, state: "full", label: "" })));
    const hidden = (markup: string, id: string) => new RegExp(`data-prop="${id}"[^>]*><g opacity="0"`).test(markup);
    const early = renderToStaticMarkup(<SceneView scene={value} frame={40} fps={FPS} frames={300} />);
    const late = renderToStaticMarkup(<SceneView scene={value} frame={200} fps={FPS} frames={300} />);
    expect(hidden(early, "coil")).toBe(false);
    expect(hidden(early, "flask")).toBe(true);
    expect(hidden(late, "flask")).toBe(false);
    expect(backdropOf(late)).not.toBe(backdropOf(early));
  });
});

// The back layer is the svg's first child: its transform is all that moves the backdrop.
const backdropOf = (markup: string) => markup.match(/<svg[^>]*><g data-layer="back" transform="([^"]+)"/)?.[1];

describe("motion", () => {
  const strip = (motionFixture as RenderProps).shots.filter((shot): shot is SceneShot => shot.kind === "scene");
  const scenes = strip.map((shot) => shot.scene);
  const at = (k: number, frame: number, list = scenes) =>
    renderToStaticMarkup(<SceneView scene={list[k]} before={list.slice(0, k)} frame={frame} fps={FPS} frames={strip[k]?.frames ?? 120} />);
  const middle = (k: number, list = scenes) => at(k, Math.round((strip[k]?.frames ?? 120) / 2), list);
  // The picture without its words, so two scenes never differ by their labels alone.
  const picture = (markup: string) => markup.replace(/<text[^>]*>[^<]*<\/text>/g, "").replace(/ data-[a-z]+="[^"]*"/g, "");
  const figureOf = (markup: string, who = "female") => markup.match(new RegExp(`translate\\(([-\\d.]+) [-\\d.]+\\)"><g data-character="${who}"`))?.[1];
  const poseOf = (markup: string, who = "female") => markup.match(new RegExp(`data-character="${who}"[^>]*data-pose="(\\w+)"`))?.[1];

  it("records seven consecutive scenes of the real lab run, four of them showing the same tank and coil", () => {
    expect(scenes).toHaveLength(7);
    expect(scenes.every((value) => value.setting === "lab")).toBe(true);
    const same = scenes.slice(1, 5).map((value) => value.props!.map((prop) => `${prop.id}:${prop.state}`).join());
    expect(new Set(same).size).toBe(1);
  });

  it("never draws two consecutive scenes of the real run alike at their middle frames: the figure moves and changes pose", () => {
    for (let k = 1; k < scenes.length; k += 1) {
      const before = middle(k - 1);
      const now = middle(k);
      expect(picture(now), `scene ${k + 1}`).not.toBe(picture(before));
      expect(figureOf(now), `scene ${k + 1}`).not.toBe(figureOf(before));
      expect(poseOf(now), `scene ${k + 1}`).not.toBe(poseOf(before));
    }
  });

  it("keeps the backdrop at its one scale in every scene, drifting a little inside its margin", () => {
    for (let k = 0; k < scenes.length; k += 1) {
      for (const frame of [0, Math.round(strip[k].frames / 2), strip[k].frames - 1]) {
        const transform = backdropOf(at(k, frame));
        expect(transform, `scene ${k + 1} frame ${frame}`).toMatch(/^translate\([-\d.]+ 0\)$/);
        expect(Math.abs(Number(transform!.match(/translate\(([-\d.]+)/)![1]))).toBeLessThan(160);
      }
    }
  });

  it("still draws a scene that repeats the one before differently, with no props, one or two", () => {
    const LAB: SceneProp[] = [
      { id: "dewar", state: "cold", label: "Helio líquido" },
      { id: "coil", state: "on", label: "Cable frío" },
    ];
    for (const props of [[], LAB.slice(0, 1), LAB]) {
      const first = placed("lab", props, { pose: "point" });
      for (const second of [{ ...first, repeats: true }, first]) {
        const list = [first, second, second];
        for (const k of [1, 2]) {
          const now = middle(k, list);
          const before = middle(k - 1, list);
          expect(picture(now), `${props.length} props, scene ${k + 1}`).not.toBe(picture(before));
          expect(figureOf(now)).not.toBe(figureOf(before));
          expect(poseOf(now)).not.toBe(poseOf(before));
        }
      }
    }
  });

  it("shows a prop changing from the state it had in the scene before, its consequence included", () => {
    const { Drawn } = drawingOf("coil")!;
    const shape = (state: string, frame: number) => renderToStaticMarkup(<Drawn state={state} frame={frame} />);
    const before = placed("lab", [{ id: "coil", state: "on", label: "" }]);
    const after = placed("lab", [{ id: "coil", state: "hot", label: "" }]);
    const list = [before, after];
    const frames = Array.from({ length: 60 }, (_, n) => n);
    // Before the change the old state shows, the new one after it, and both while one fades into the other.
    expect(frames.some((frame) => at(1, frame, list).includes(shape("on", frame)))).toBe(true);
    const half = Math.round(strip[1].frames / 2);
    expect(middle(1, list)).toContain(shape("hot", half));
    expect(middle(1, list)).not.toContain(shape("on", half));
    // Without a scene before, only its own state is ever drawn.
    expect(frames.some((frame) => at(0, frame, [after]).includes(shape("on", frame)))).toBe(false);
  });

  it("brings each prop in from where it belongs: along the floor, down onto a surface, swinging on the wall", () => {
    const arrival = (markup: string, id: string) => markup.match(new RegExp(`data-prop="${id}"[^>]*><g opacity="[\\d.]+" transform="([^"]+)"`))?.[1];
    const value = placed("clinic", [{ id: "xray", state: "on", label: "" }]);
    const lab = placed("lab", [
      { id: "dewar", state: "cold", label: "" },
      { id: "coil", state: "on", label: "" },
    ]);
    const entering = (scene: Scene, id: string) => {
      for (let frame = 0; frame < 60; frame += 1) {
        const markup = renderToStaticMarkup(<SceneView scene={scene} frame={frame} fps={FPS} frames={120} />);
        if (!new RegExp(`data-prop="${id}"[^>]*><g opacity="0"`).test(markup)) return arrival(markup, id);
      }
    };
    expect(entering(lab, "dewar")).toMatch(/^translate\(-?[1-9][\d.]* 0\)$/);
    expect(entering(lab, "coil")).toMatch(/^translate\(0 -[1-9][\d.]*\)$/);
    expect(entering(value, "xray")).toMatch(/^rotate\(-[1-9][\d.]* /);
    for (const [scene, id] of [[lab, "dewar"], [lab, "coil"], [value, "xray"]] as const) {
      expect(arrival(renderToStaticMarkup(<SceneView scene={scene} frame={60} fps={FPS} frames={120} />), id)).toMatch(/^(translate\(0 0\)|rotate\(0 )/);
    }
  });

  // The boxes a scene's middle frame draws: the protagonist's whole reach, the furniture, and each prop.
  const boxesOf = (markup: string, value: Scene) => {
    const layout = layoutOf(CATALOG.settings.find((s) => s.id === value.setting)?.id ?? "generic");
    const x = Number(figureOf(markup, value.protagonist));
    const [, mood, pose, mirrored] = markup.match(new RegExp(`data-character="${value.protagonist}" data-mood="(\\w+)" data-pose="(\\w+)" transform="[^"]*?( scale\\(-1 1\\))?"`))!;
    const reach = reachOf(pose as Pose, mood as Mood);
    const [left, right] = mirrored ? [-reach.right, -reach.left] : [reach.left, reach.right];
    const figure = { x: x + left, y: layout.figure.y + reach.top, width: right - left, height: -reach.top };
    const props = [...markup.matchAll(/data-prop="([^"]+)" data-state="[^"]+" transform="translate\(([-\d.]+) ([-\d.]+)\)"/g)].map(([, id, px, py]) => {
      const slot = layout.slots.find((s) => s.x === Number(px) && s.y === Number(py))!;
      return { id, box: boxOf(slot, drawingOf(id)!.top) };
    });
    return { figure, surfaces: layout.surfaces, props };
  };

  it("never stands the figure in front of a surface or a prop, whichever prop the scene is about, labels drawn over it", () => {
    const settings = CATALOG.settings.filter((setting) => layoutOf(setting.id).surfaces.length > 0);
    expect(settings.map((setting) => setting.id).sort()).toEqual(["classroom", "clinic", "generic", "lab", "office"]);
    const check = (list: Scene[], name: string) => {
      for (let k = 0; k < list.length; k += 1) {
        const markup = middle(k, list);
        const { figure, surfaces, props } = boxesOf(markup, list[k]);
        for (const surface of surfaces) expect(meets(figure, surface), `${name} scene ${k + 1} surface ${JSON.stringify(surface)}`).toBe(false);
        expect(figure.x, `${name} scene ${k + 1} left edge`).toBeGreaterThanOrEqual(120);
        expect(figure.x + figure.width, `${name} scene ${k + 1} right edge`).toBeLessThanOrEqual(1800);
        for (const prop of props) expect(meets(figure, prop.box), `${name} scene ${k + 1} ${prop.id}`).toBe(false);
        const label = markup.indexOf("<text");
        if (label >= 0) expect(label, `${name} scene ${k + 1} label`).toBeGreaterThan(markup.indexOf(`data-character="${list[k].protagonist}"`));
      }
    };
    for (const setting of settings) {
      // Every prop the setting holds on a surface or a wall comes into focus, changing state, among the others.
      const held = setting.props.filter((prop) => prop.placement !== "floor");
      for (const focus of held) {
        const others = setting.props.filter((prop) => prop.id !== focus.id).slice(0, 2);
        const shown = (state: string) => [focus, ...others].map((prop) => ({ id: prop.id, state: prop.id === focus.id ? state : prop.states[0], label: `Etiqueta ${prop.id}` }));
        const list = [placed(setting.id, shown(focus.states[0])), ...focus.states.map((state) => placed(setting.id, shown(state), { pose: "point" }))];
        check([...list, { ...list.at(-1)!, repeats: true }], `${setting.id} ${focus.id}`);
      }
    }
    check(scenes, "real run");
  });

  // Every prop drawn at a frame, staying, coming in or leaving, with its place, visibility and box.
  type Drawn = { id: string; leaving: boolean; place: string; opacity: number; arrival: string; box: Box };
  const drawnProps = (markup: string): Drawn[] =>
    [...markup.matchAll(/data-(prop|leaving)="([^"]+)" data-state="[^"]+" transform="translate\(([-\d.]+) ([-\d.]+)\)"><g opacity="([-\d.e]+)" transform="([^"]+)"><g transform="scale\(([\d.]+)\)"/g)].map(
      ([, kind, id, px, py, opacity, arrival, scale]) => {
        const [x, y, s] = [Number(px), Number(py), Number(scale)];
        let box = boxOf({ x, y, scale: s }, drawingOf(id)!.top);
        const shift = arrival.match(/^translate\(([-\d.]+) ([-\d.]+)\)$/);
        const turn = arrival.match(/^rotate\(([-\d.]+) ([-\d.]+) ([-\d.]+)\)$/);
        if (shift) box = { ...box, x: box.x + Number(shift[1]), y: box.y + Number(shift[2]) };
        if (turn) {
          const [angle, cx, cy] = [(Number(turn[1]) * Math.PI) / 180, x + Number(turn[2]), y + Number(turn[3])];
          const corners = [[box.x, box.y], [box.x + box.width, box.y], [box.x, box.y + box.height], [box.x + box.width, box.y + box.height]].map(([px2, py2]) => [
            cx + (px2 - cx) * Math.cos(angle) - (py2 - cy) * Math.sin(angle),
            cy + (px2 - cx) * Math.sin(angle) + (py2 - cy) * Math.cos(angle),
          ]);
          const xs = corners.map((c) => c[0]);
          const ys = corners.map((c) => c[1]);
          box = { x: Math.min(...xs), y: Math.min(...ys), width: Math.max(...xs) - Math.min(...xs), height: Math.max(...ys) - Math.min(...ys) };
        }
        return { id, leaving: kind === "leaving", place: `${x} ${y}`, opacity: Number(opacity), arrival, box };
      },
    );
  const settled = (arrival: string) => /^(translate\(0 0\)|rotate\(0 )/.test(arrival);

  // Scenes that keep two props, drop one and bring one, then swap two at once, through each prop's states.
  const sequenceOf = (setting: (typeof CATALOG.settings)[number]) => {
    const ids = setting.props.map((prop) => prop.id);
    const windows = [[0, 1, 2], [1, 2, 3], [2, 3, 4], [3, 4, 0], [0, 1, 2], [2, 3, 4], [4, 0, 1]];
    return windows.map((window, n) =>
      placed(
        setting.id,
        window.map((i) => {
          const prop = setting.props[i % ids.length];
          return { id: prop.id, state: prop.states[n % prop.states.length], label: `Etiqueta ${prop.id}` };
        }),
        { pose: "point" },
      ),
    );
  };

  const checkContinuity = (list: Scene[], name: string) => {
    for (let k = 0; k < list.length; k += 1) {
      const length = strip[k]?.frames ?? 120;
      const half = Math.round(length / 2);
      const frames = Array.from({ length: Math.ceil(half / 3) + 1 }, (_, n) => Math.min(half, n * 3));
      const sheets = frames.map((frame) => drawnProps(at(k, frame, list)));
      const ids = (list[k].props ?? []).map((prop) => prop.id);
      const earlier = k > 0 ? drawnProps(middle(k - 1, list)).filter((prop) => !prop.leaving) : [];
      const was = new Map(earlier.map((prop) => [prop.id, prop.place]));
      const now = sheets.at(-1)!.filter((prop) => !prop.leaving);
      const here = `${name} scene ${k + 1}`;
      expect(now.map((prop) => prop.id).sort(), here).toEqual([...ids].sort());
      const staying = now.filter((prop) => was.has(prop.id));
      for (const prop of staying) {
        // A prop that stays keeps its place and is there, settled, from the first frame.
        expect(prop.place, `${here} ${prop.id} stays`).toBe(was.get(prop.id));
        const first = sheets[0].find((p) => p.id === prop.id && !p.leaving)!;
        expect(first.opacity, `${here} ${prop.id} no entrance`).toBe(1);
        expect(settled(first.arrival), `${here} ${prop.id} no entrance`).toBe(true);
      }
      const left = earlier.filter((prop) => !ids.includes(prop.id));
      const layout = layoutOf(list[k].setting!);
      for (const prop of now.filter((p) => !was.has(p.id))) {
        // A prop that comes in starts hidden, never where a prop stays, and not where one just left while
        // another place of its kind is free.
        expect(sheets[0].find((p) => p.id === prop.id && !p.leaving)!.opacity, `${here} ${prop.id} enters`).toBe(0);
        expect(staying.map((p) => p.place), `${here} ${prop.id}`).not.toContain(prop.place);
        const vacated = left.find((p) => p.place === prop.place);
        if (vacated) {
          const kind = placementOf(CATALOG.settings.find((s) => s.id === list[k].setting)!.props.find((p) => p.id === prop.id)!);
          const free = layout.slots.filter((slot) => slot.holds.includes(kind) && !now.some((p) => p.place === `${slot.x} ${slot.y}`) && !was.has(`${slot.x} ${slot.y}`) && !earlier.some((p) => p.place === `${slot.x} ${slot.y}`));
          expect(free, `${here} ${prop.id} took ${vacated.id}'s place while one was free`).toEqual([]);
          // Then the one leaving is gone before the new one shows.
          for (const sheet of sheets) {
            const showing = sheet.find((p) => p.id === prop.id && !p.leaving)!.opacity > 0;
            if (showing) expect(sheet.some((p) => p.leaving && p.place === prop.place && p.opacity > 0), `${here} ${prop.id} over ${vacated.id}`).toBe(false);
          }
        }
      }
      for (const prop of left) {
        // A prop that leaves is drawn leaving from its place at the start, and is gone by the middle.
        const start = sheets[1].find((p) => p.leaving && p.id === prop.id);
        expect(start?.place, `${here} ${prop.id} leaves`).toBe(prop.place);
        expect(start!.opacity, `${here} ${prop.id} leaves`).toBeGreaterThan(0);
        expect(sheets.at(-1)!.some((p) => p.leaving && p.id === prop.id && p.opacity > 0), `${here} ${prop.id} gone`).toBe(false);
      }
      if (k === 0) expect(sheets[0].filter((p) => !p.leaving).every((p) => p.opacity === 0), `${here} all enter`).toBe(true);
      for (const [n, sheet] of sheets.entries()) {
        const shown = sheet.filter((p) => p.opacity > 0);
        for (const [i, a] of shown.entries()) {
          for (const b of shown.slice(i + 1)) expect(meets(a.box, b.box), `${here} frame ${frames[n]}: ${a.id} meets ${b.id}`).toBe(false);
        }
      }
    }
  };

  it("keeps, brings in or takes out each prop between consecutive scenes, never two in one place, in every setting", () => {
    for (const setting of CATALOG.settings) checkContinuity(sequenceOf(setting), setting.id);
    checkContinuity(scenes, "real run");
  });

  // The companion's whole reach where it stands, from its group's place, pose and facing.
  const companionBoxOf = (markup: string): (Box & { at: number }) | null => {
    const found = markup.match(/data-companion="\w+" data-pose="(\w+)" data-facing="(-?1)" transform="translate\(([-\d.]+) ([-\d.]+)\)"><g transform="scale\(([\d.]+)\)"><g data-character="\w+" data-mood="(\w+)"/);
    if (!found) return null;
    const [, pose, facing, px, py, scale, mood] = found;
    const reach = reachOf(pose as Pose, mood as Mood);
    const [left, right] = facing === "1" ? [reach.left, reach.right] : [-reach.right, -reach.left];
    const [x, y, s] = [Number(px), Number(py), Number(scale)];
    return { x: x + left * s, y: y + reach.top * s, width: (right - left) * s, height: -reach.top * s, at: x };
  };

  it("stands a companion clear of the protagonist, the furniture and every prop, in every setting", () => {
    for (const setting of CATALOG.settings) {
      const { surfaces } = layoutOf(setting.id);
      const count = setting.props.length;
      for (const n of [1, 2, 3]) {
        for (const [i, focus] of setting.props.entries()) {
          const others = [1, 2, 3, 4].map((d) => setting.props[(i + d) % count]);
          const shown = (props: typeof others, state: string) =>
            props.map((prop) => ({ id: prop.id, state: prop.id === focus.id ? state : prop.states[0], label: `Etiqueta ${prop.id}` }));
          const first = [focus, ...others.slice(0, n - 1)];
          // One prop leaves and another comes in, the one in focus changing again.
          const swapped = [focus, ...others.slice(1, n)];
          const list = [shown(first, focus.states[0]), shown(first, focus.states[1]), shown(swapped, focus.states[2] ?? focus.states[0])].map((props) =>
            placed(setting.id, props, { companion: "male" }),
          );
          for (let k = 0; k < list.length; k += 1) {
            const here = `${setting.id} ${n} props, ${focus.id} in focus, scene ${k + 1}`;
            const markup = middle(k, list);
            const protagonist = boxesOf(markup, list[k]).figure;
            const companion = companionBoxOf(markup);
            expect(companion, `${here} companion`).not.toBeNull();
            expect(companion!.x, `${here} companion left edge`).toBeGreaterThanOrEqual(120);
            expect(companion!.x + companion!.width, `${here} companion right edge`).toBeLessThanOrEqual(1800);
            expect(meets(protagonist, companion!), `${here} protagonist meets companion`).toBe(false);
            for (const surface of surfaces) expect(meets(companion!, surface), `${here} companion on furniture`).toBe(false);
            // Props where they rest and all along their way in or out, against both figures where they stand.
            const length = strip[k]?.frames ?? 120;
            for (let frame = 0; frame <= length / 2; frame += 3) {
              for (const prop of drawnProps(at(k, frame, list)).filter((p) => p.opacity > 0)) {
                expect(meets(protagonist, prop.box), `${here} frame ${frame}: protagonist meets ${prop.id}`).toBe(false);
                expect(meets(companion!, prop.box), `${here} frame ${frame}: companion meets ${prop.id}`).toBe(false);
              }
            }
            // It keeps its place from the scene before while that place is still clear.
            if (k > 0) {
              const was = companionBoxOf(middle(k - 1, list))!;
              const props = drawnProps(markup).filter((p) => !p.leaving).map((p) => p.box);
              const clear = ![protagonist, ...surfaces, ...props].some((box) => meets(box, { ...was, x: was.x - 16, width: was.width + 32 }));
              if (clear) expect(companion!.at, `${here} companion stays`).toBe(was.at);
            }
          }
        }
      }
    }
    // Some 6000 frames are drawn: more than the default few seconds on a slow machine.
  }, 30_000);

  // A label of the longest length a script may write.
  const longest = (id: string) => `${id} `.padEnd(CATALOG.limits.label_chars, "x");
  const EDGE = 60;

  // Where a layer has drifted to at this frame.
  const shiftOf = (markup: string, layer: string) => Number(markup.match(new RegExp(`data-layer="${layer}" transform="translate\\(([-\\d.]+) 0\\)"`))?.[1] ?? 0);
  // Every label showing at this frame, where it shows on screen: its layer's drift and its prop's way in or out.
  const shownLabelsOf = (markup: string) =>
    [...markup.matchAll(/<g data-labels="(\w+)" transform="translate\(([-\d.]+) 0\)">((?:<g data-label[^>]*>.*?<\/g>)*)<\/g>/g)].flatMap(([, , drift, group]) =>
      [...group.matchAll(/data-label="([^"]+)" opacity="([-\d.e]+)"(?: transform="translate\(([-\d.]+) ([-\d.]+)\)")?><rect x="([-\d.]+)" y="([-\d.]+)" width="([\d.]+)" height="([\d.]+)"/g)]
        .filter(([, , opacity]) => Number(opacity) > 0)
        .map(([, id, , dx, dy, x, y, width, height]) => ({
          id,
          box: { x: Number(x) + Number(dx ?? 0) + Number(drift), y: Number(y) + Number(dy ?? 0), width: Number(width), height: Number(height) },
        })),
    );

  it("never lets a label cross a figure, another label or the frame's margin, at any frame, in every setting", () => {
    for (const setting of CATALOG.settings) {
      const count = setting.props.length;
      for (const [companion, mood] of [["", "neutral"], ["male", "neutral"], ["", "puzzled"], ["male", "puzzled"]] as const) {
        for (const n of [1, 2, 3]) {
          for (const [i, focus] of setting.props.entries()) {
            const others = [1, 2, 3, 4].map((d) => setting.props[(i + d) % count]);
            const shown = (props: typeof others, state: string) =>
              props.map((prop) => ({ id: prop.id, state: prop.id === focus.id ? state : prop.states[0], label: longest(prop.id) }));
            const first = [focus, ...others.slice(0, n - 1)];
            const swapped = [focus, ...others.slice(1, n)];
            const list = [shown(first, focus.states[0]), shown(first, focus.states[1]), shown(swapped, focus.states[2] ?? focus.states[0])].map((props) =>
              placed(setting.id, props, { companion, mood }),
            );
            for (let k = 0; k < list.length; k += 1) {
              const length = strip[k]?.frames ?? 120;
              for (const frame of [...Array.from({ length: Math.ceil(length / 6) }, (_, m) => m * 6), Math.round(length / 2)]) {
                const here = `${setting.id} ${companion || "alone"} ${mood} ${n} props, ${focus.id} in focus, scene ${k + 1} frame ${frame}`;
                const markup = at(k, frame, list);
                const mid = shiftOf(markup, "mid");
                const moved = (box: Box) => ({ ...box, x: box.x + mid });
                const figures = [moved(boxesOf(markup, list[k]).figure)];
                const other = companionBoxOf(markup);
                if (other) figures.push(moved(other));
                const labels = shownLabelsOf(markup);
                if (frame === Math.round(length / 2)) expect(labels.length, here).toBe(list[k].props!.length);
                for (const [j, label] of labels.entries()) {
                  const { box } = label;
                  expect(box.x, `${here} ${label.id} left margin`).toBeGreaterThanOrEqual(EDGE);
                  expect(box.x + box.width, `${here} ${label.id} right margin`).toBeLessThanOrEqual(1920 - EDGE);
                  expect(box.y, `${here} ${label.id} top margin`).toBeGreaterThanOrEqual(EDGE);
                  expect(box.y + box.height, `${here} ${label.id} bottom margin`).toBeLessThanOrEqual(1080 - EDGE);
                  for (const figure of figures) expect(meets(box, figure), `${here} ${label.id} crosses a figure`).toBe(false);
                  for (const next of labels.slice(j + 1)) expect(meets(box, next.box), `${here} ${label.id} meets ${next.id}`).toBe(false);
                }
                // A leader line crosses no other label and no figure.
                for (const [, id, x1, y1, x2, y2] of markup.matchAll(/<line data-leader="([^"]+)" x1="([-\d.]+)" y1="([-\d.]+)" x2="([-\d.]+)" y2="([-\d.]+)"/g)) {
                  const owner = labels.find((label) => label.id === id);
                  if (!owner) continue;
                  const [, rx, ry] = markup.match(new RegExp(`data-label="${id}"[^>]*><rect x="([-\\d.]+)" y="([-\\d.]+)"`))!;
                  const [dx, dy] = [owner.box.x - Number(rx), owner.box.y - Number(ry)];
                  // Points along the line, where it shows on screen.
                  const points = Array.from({ length: 41 }, (_, m) => m / 40).map((t) => ({
                    x: Number(x1) + (Number(x2) - Number(x1)) * t + dx,
                    y: Number(y1) + (Number(y2) - Number(y1)) * t + dy,
                  }));
                  const inside = (box: Box) => points.some((p) => p.x > box.x && p.x < box.x + box.width && p.y > box.y && p.y < box.y + box.height);
                  for (const label of labels.filter((l) => l.id !== id)) expect(inside(label.box), `${here} ${id}'s line crosses ${label.id}`).toBe(false);
                  for (const figure of figures) expect(inside(figure), `${here} ${id}'s line crosses a figure`).toBe(false);
                }
              }
            }
          }
        }
      }
    }
    // Some 22000 frames are drawn.
  }, 240_000);

  it("stages the office scene after one drawn with its panel as a first scene: every prop comes in, the figure from its home", () => {
    const home = layoutOf("office").figure.x;
    const props = [
      { id: "computer", state: "off", label: "Equipo" },
      { id: "chart", state: "up", label: "Ventas" },
    ];
    const plain = placed("office", props, { companion: "male" });
    const changed = placed("office", [{ ...props[0], state: "on" }, props[1]], { companion: "male" });
    const desk = scene({ setting: "office", props, companion: "male" });
    expect(desk.panel).not.toBeNull();
    for (const [list, after] of [[[desk, plain], 1], [[plain, desk, changed], 2]] as const) {
      const stage = stagesOf([...list])[after];
      const here = `${list.length} scenes, scene ${after + 1}`;
      expect([...stage.stays], `${here} stays`).toEqual([]);
      expect(stage.exits, `${here} exits`).toEqual([]);
      expect([...stage.was], `${here} changed`).toEqual([]);
      expect(stage.from, `${here} walks from`).toBe(home);
      // Drawn: both props come in from the first frames, none shows as it was in a scene never drawn.
      const markup = at(after, 0, [...list]);
      const arrival = (id: string) => markup.match(new RegExp(`data-prop="${id}"[^>]*><g opacity="[\\d.]+" transform="([^"]+)"`))?.[1];
      for (const prop of props) expect(arrival(prop.id), `${here} ${prop.id} comes in`).not.toMatch(/^translate\(0 0\)$/);
    }
  });

  it("stages a list of scenes as it stages them one more at a time, staging each shorter list once", () => {
    const sequence = sequenceOf(CATALOG.settings.find((setting) => setting.id === "site")!);
    // The same scenes under another key, so this staging starts from nothing.
    const whole = stagesOf(sequence.map((value) => ({ ...value, cold: true }) as Scene));
    const grown = sequence.map((_, k) => stagesOf(sequence.slice(0, k + 1)));
    const plain = (stages: unknown) => JSON.stringify(stages, (_, value) => (value instanceof Set || value instanceof Map ? [...value] : value));
    expect(plain(whole)).toBe(plain(grown.at(-1)));
    // Each longer list reuses the stages of the one before it: the same objects, staged once.
    for (let k = 1; k < grown.length; k += 1) {
      for (let j = 0; j < k; j += 1) expect(grown[k][j], `list of ${k + 1}, scene ${j + 1}`).toBe(grown[k - 1][j]);
    }
  });

  it("keeps every place, its prop with its glow and a longest label, inside the frame at both ends of the camera's drift", () => {
    for (const setting of CATALOG.settings) {
      const { slots } = layoutOf(setting.id);
      for (const slot of slots) {
        const drift = driftOf(slot.layer);
        for (const prop of setting.props.filter((p) => slot.holds.includes(placementOf(p)))) {
          const { top } = drawingOf(prop.id)!;
          // The glow behind the prop in focus is an ellipse 0.42 of its height across each way.
          const half = Math.max(140, 0.42 * top) * slot.scale;
          const here = `${setting.id} ${prop.id}@${slot.x}`;
          expect(slot.x - half - drift, here).toBeGreaterThanOrEqual(EDGE);
          expect(slot.x + half + drift, here).toBeLessThanOrEqual(1920 - EDGE);
          expect(slot.y - top * slot.scale, here).toBeGreaterThanOrEqual(0);
        }
      }
      // Labels, rendered, in every scene of a sequence, with the longest text.
      const list = sequenceOf(setting).map((value) => ({ ...value, props: value.props!.map((p) => ({ ...p, label: longest(p.id) })) }));
      for (let k = 0; k < list.length; k += 1) {
        const markup = middle(k, list);
        for (const [, layer, group] of markup.matchAll(/<g data-labels="(\w+)"[^>]*>((?:<g data-label[^>]*>.*?<\/g>)*)<\/g>/g)) {
          const drift = driftOf(layer as Slot["layer"]);
          for (const [, x, y, width] of group.matchAll(/<rect x="([-\d.]+)" y="([-\d.]+)" width="([\d.]+)"/g)) {
            const here = `${setting.id} scene ${k + 1} label`;
            expect(Number(x) - drift, here).toBeGreaterThanOrEqual(EDGE);
            expect(Number(x) + Number(width) + drift, here).toBeLessThanOrEqual(1920 - EDGE);
            expect(Number(y), here).toBeGreaterThanOrEqual(EDGE);
          }
        }
      }
    }
  });

  it("puts two props of one kind as far apart as the setting allows, so their labels never stack when there is room", () => {
    const labelsOf = (markup: string) =>
      [...markup.matchAll(/data-label="([^"]*)" opacity="[\d.]+"><rect x="([-\d.]+)" y="([-\d.]+)" width="([\d.]+)" height="([\d.]+)"/g)].map(([, id, x, y, width, height]) => ({
        id,
        box: { x: Number(x), y: Number(y), width: Number(width), height: Number(height) },
      }));
    for (const setting of CATALOG.settings) {
      const { slots } = layoutOf(setting.id);
      for (const kind of CATALOG.placements) {
        const props = setting.props.filter((prop) => placementOf(prop) === kind);
        const xs = slots.filter((slot) => slot.holds.includes(kind)).map((slot) => slot.x);
        if (props.length < 3 || xs.length < 3) continue;
        const widest = Math.max(...xs) - Math.min(...xs);
        const [a, b, c] = props.map((prop) => ({ id: prop.id, state: prop.states[0], label: longest(prop.id) }));
        // Both coming in at once: the two ends of the row. Then one staying and another coming in as the
        // other leaves: the free place farthest from the one staying, never the place just left.
        const list = [placed(setting.id, [a, b]), placed(setting.id, [a, c])];
        const xOf = (markup: string, id: string) => Number(placesOfMarkup(markup)[id].split(" ")[0]);
        const first = middle(0, list);
        const [ax, bx] = [xOf(first, a.id), xOf(first, b.id)];
        const free = xs.filter((x) => x !== ax && x !== bx);
        const expected = [widest, Math.max(...free.map((x) => Math.abs(x - ax)))];
        for (let k = 0; k < list.length; k += 1) {
          const markup = middle(k, list);
          const here = `${setting.id} ${kind} scene ${k + 1}`;
          const other = k === 0 ? b.id : c.id;
          expect(Math.abs(xOf(markup, other) - xOf(markup, a.id)), here).toBe(expected[k]);
          // Room for two longest labels side by side: they stand next to each other, never one over the other.
          if (expected[k] >= CATALOG.limits.label_chars * 19 + 44) {
            const [one, two] = labelsOf(markup).sort((p, q) => p.box.x - q.box.x);
            expect(one.box.x + one.box.width, `${here} stacked`).toBeLessThanOrEqual(two.box.x);
          }
        }
      }
    }
  });

  it("lifts a label clear of the others, so none hides another", () => {
    for (const setting of CATALOG.settings) {
      const list = sequenceOf(setting);
      for (let k = 0; k < list.length; k += 1) {
        const labels = [...middle(k, list).matchAll(/data-label="[^"]*" opacity="[\d.]+"><rect x="([-\d.]+)" y="([-\d.]+)" width="([\d.]+)" height="([\d.]+)"/g)].map(
          ([, x, y, width, height]) => ({ x: Number(x), y: Number(y), width: Number(width), height: Number(height) }),
        );
        expect(labels.length, `${setting.id} scene ${k + 1}`).toBe(list[k].props!.length);
        for (const [i, a] of labels.entries()) for (const b of labels.slice(i + 1)) expect(meets(a, b), `${setting.id} scene ${k + 1}`).toBe(false);
      }
    }
  });

  it("draws unknown or missing scenes before this one without failing, and leaves the office panel as it was", () => {
    const odd = [{} as Scene, placed("spaceship", [{ id: "laser", state: "x", label: "" }]), { ...placed("lab", []), props: undefined }];
    const markup = renderToStaticMarkup(<SceneView scene={placed("lab", [{ id: "coil", state: "on", label: "" }])} before={odd} frame={60} fps={FPS} frames={120} />);
    expect(markup).toContain('data-setting="lab"');
    expect(propsOf(markup)).toEqual(["coil:on"]);
    const desk = renderToStaticMarkup(<SceneView scene={scene()} frame={45} fps={FPS} />);
    expect(renderToStaticMarkup(<SceneView scene={scene()} before={scenes} frame={45} fps={FPS} />)).toBe(desk);
  });
});

describe("framing", () => {
  const LAB: SceneProp[] = [
    { id: "dewar", state: "cold", label: "Helio líquido" },
    { id: "coil", state: "on", label: "Cable frío" },
  ];

  it("draws every scene in the setting's one fixed framing, whatever framing name it was recorded with", () => {
    const fixed = drawn(placed("lab", LAB));
    expect(fixed).not.toContain("data-shot");
    expect(fixed).not.toContain("scale(-1 1)");
    for (const name of ["wide", "close", "mirror", "foreground", "", "__proto__"]) {
      expect(drawn({ ...placed("lab", LAB), shot: name } as Scene), name).toBe(fixed);
    }
  });

  it("offers no framings in the catalog", () => {
    expect(Object.keys(CATALOG)).not.toContain("shots");
  });
});

describe("timeline", () => {
  it("stages a scene after the video's scenes before it, past cards and maps, in order", async () => {
    const { scenesBefore } = await import("../src/Video");
    const shots = (motionFixture as RenderProps).shots as SceneShot[];
    const card = { kind: "card", from: 0, frames: 30, card: {}, reveals: [] } as unknown as RenderProps["shots"][number];
    const timeline = [shots[0], card, shots[1], card, card, shots[2]];
    expect(scenesBefore(timeline, 5)).toEqual([shots[0].scene, shots[1].scene]);
    expect(scenesBefore(timeline, 0)).toEqual([]);
  });
});
