import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import anecdote from "../fixtures/anecdote.props.json";
import { CardView } from "../src/cards";
import { cardScale, focusTimes, LAYOUTS, litAt, MIN_SCALE, panelsOf } from "../src/composed";
import type { Card, ComposedLayout, ComposedPanel, RenderProps } from "../src/props";
import { SceneView } from "../src/scenes";

const FPS = 30;

describe("existing shots", () => {
  it("render the anecdote fixture's markup as before the composed scene", () => {
    const props = anecdote as unknown as RenderProps;
    const markup = props.shots.map((shot) => {
      const frame = Math.round(shot.frames * 0.7);
      if (shot.kind === "card") return renderToStaticMarkup(<CardView card={shot.card} reveals={shot.reveals} frame={frame} fps={FPS} />);
      if (shot.kind === "scene") return renderToStaticMarkup(<SceneView scene={shot.scene} frame={frame} fps={FPS} frames={shot.frames} />);
      return "";
    });
    expect(markup).toMatchSnapshot();
  });
});

const card = (template: Card["template"], text: string): Card => ({ template, title: "", subtitle: "", text, bullets: [], sections: [], numbers: [], source: "" });
const panel = (template: Card["template"], text: string, focusAt?: number): ComposedPanel => ({ card: card(template, text), reveals: [0], focusAt });

describe("composed layouts", () => {
  const meets = (a: { x: number; y: number; width: number; height: number }, b: typeof a) =>
    a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
  it.each(Object.keys(LAYOUTS) as ComposedLayout[])("%s keeps its panels inside the frame and apart", (name) => {
    const { boxes, stand } = LAYOUTS[name];
    expect(boxes.length).toBeGreaterThanOrEqual(1);
    expect(boxes.length).toBeLessThanOrEqual(3);
    for (const box of boxes) {
      expect(box.x).toBeGreaterThan(0);
      expect(box.y).toBeGreaterThan(0);
      expect(box.x + box.width).toBeLessThan(1920);
      expect(box.y + box.height).toBeLessThan(1080);
    }
    boxes.forEach((a, i) => boxes.slice(i + 1).forEach((b) => expect(meets(a, b)).toBe(false)));
    // Where the figure stands is clear of every panel, from the panel's side or below it.
    if (stand) for (const box of boxes) expect(stand.to <= box.x || stand.from >= box.x + box.width || stand.top >= box.y + box.height).toBe(true);
  });
});

describe("columns", () => {
  it.each([["columns-2"], ["columns-3"]] as [ComposedLayout][])("%s spans the frame with a narrow gap, so its cards draw large", (name) => {
    const { boxes } = LAYOUTS[name];
    expect(boxes[0].x).toBeLessThanOrEqual(48);
    expect(1920 - (boxes.at(-1)!.x + boxes.at(-1)!.width)).toBeLessThanOrEqual(48);
    boxes.slice(1).forEach((box, n) => {
      const gap = box.x - (boxes[n].x + boxes[n].width);
      expect(gap).toBeGreaterThanOrEqual(24);
      expect(gap).toBeLessThanOrEqual(32);
    });
    // Body text of 50 px at full frame draws at 28 px or more.
    for (const box of boxes) expect(50 * cardScale(box)).toBeGreaterThanOrEqual(28);
  });
  it("draws every card in every layout at the smallest readable scale or more", () => {
    for (const { boxes } of Object.values(LAYOUTS)) for (const box of boxes) expect(cardScale(box)).toBeGreaterThanOrEqual(MIN_SCALE);
  });
});

describe("focus", () => {
  it("lights the panels one after another, each staying lit", () => {
    const at = focusTimes([undefined, undefined, undefined], 150);
    expect(at[0]).toBeLessThan(at[1]);
    expect(at[1]).toBeLessThan(at[2]);
    expect(at[2]).toBeLessThan(150);
    expect(litAt(at[1] - 1, at[1])).toBe(0);
    expect(litAt(149, at[0])).toBe(1);
    expect(litAt(149, at[1])).toBe(1);
  });
  it("keeps a focus time the shot gives", () => {
    expect(focusTimes([10, 90], 150)).toEqual([10, 90]);
  });
  it("lights a single panel from the first frame", () => {
    expect(litAt(0, focusTimes([undefined], 150)[0])).toBe(1);
  });
});

describe("no repeat", () => {
  it("drops a slide shown before in the same scene, keeping the first", () => {
    const panels = [panel("quote", "Criostato"), panel("statement", "Helio"), panel("quote", "Criostato", 80)];
    expect(panelsOf(panels, 3)).toEqual(panels.slice(0, 2));
  });
  it("keeps the same text in another template, and stops at the layout's panels", () => {
    const panels = [panel("quote", "Criostato"), panel("statement", "Criostato"), panel("number", "x")];
    expect(panelsOf(panels, 2)).toEqual(panels.slice(0, 2));
  });
});
