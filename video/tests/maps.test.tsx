import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import chainFixture from "../fixtures/chain.props.json";
import fixture from "../fixtures/maps.props.json";
import { MapView } from "../src/maps";
import type { MapShot, RenderProps } from "../src/props";

const FPS = 30;
// Laid out by the pipeline from a recorded script: a graph with its caption, then a table.
const [graph, table] = (fixture as RenderProps).shots as MapShot[];
const steps: MapShot = {
  kind: "map",
  from: 0,
  frames: 600,
  map: {
    kind: "steps",
    nodes: [
      { id: "a", label: "Entrevista", stage: 1 },
      { id: "b", label: "Prueba que falla", stage: 2 },
      { id: "c", label: "Commit", stage: 3 },
    ],
    edges: [],
    columns: [],
    rows: [],
  },
  caption: "",
  layout: null,
  reveals: [0, 120, 240],
  highlights: [
    { at: 360, part: 0 },
    { at: 480, part: 2 },
  ],
};
const SHOTS = { graph, table, steps };

const still = (shot: MapShot, frame: number) => renderToStaticMarkup(<MapView shot={shot} frame={frame} fps={FPS} />);

const partOf = (markup: string, part: number) => {
  const match = markup.match(new RegExp(`<[^>]*data-part="${part}"[^>]*>`));
  if (!match) throw new Error(`part ${part} is not drawn`);
  return match[0];
};
const opacityOf = (markup: string, part: number) => Number(partOf(markup, part).match(/opacity:([\d.e-]+)/)![1]);
const highlighted = (markup: string) =>
  [...markup.matchAll(/data-part="(\d+)"[^>]*data-highlighted="true"/g)].map((match) => Number(match[1]));
const textOf = (markup: string) => markup.replace(/<[^>]+>/g, " ").replace(/&quot;/g, '"').replace(/&amp;/g, "&");

describe("MapView", () => {
  it("takes a graph, a table and steps from the props", () => {
    expect([graph.map.kind, table.map.kind]).toEqual(["graph", "table"]);
    expect(graph.layout?.nodes).toHaveLength(graph.map.nodes.length);
    expect(table.layout).toBeNull();
  });

  for (const [kind, shot] of Object.entries(SHOTS)) {
    it(`reveals each part of a ${kind} at its frame, and keeps it shown`, () => {
      for (const [part, at] of shot.reveals.entries()) {
        if (at > 0) expect(opacityOf(still(shot, at - 1), part)).toBe(0);
        expect(opacityOf(still(shot, at + 45), part)).toBeGreaterThan(0.95);
        expect(opacityOf(still(shot, shot.frames - 1), part)).toBe(1);
      }
    });

    it(`marks one part of a ${kind} at a time, from each highlight's frame`, () => {
      const first = shot.highlights[0].at;
      expect(highlighted(still(shot, first - 1))).toEqual([]);
      for (const [index, mark] of shot.highlights.entries()) {
        const until = shot.highlights[index + 1]?.at ?? shot.frames;
        expect(highlighted(still(shot, mark.at))).toEqual([mark.part]);
        expect(highlighted(still(shot, until - 1))).toEqual([mark.part]);
      }
    });

    it(`draws every label of a ${kind} as text, never under 28 px`, () => {
      const markup = still(shot, shot.frames - 1);
      const text = textOf(markup);
      // A graph's labels and caption break into the lines Graphviz laid out.
      const labels = shot.layout
        ? [...shot.layout.nodes.flatMap((node) => node.lines), ...shot.layout.caption].map((line) => line.text)
        : [...shot.map.nodes.map((node) => node.label), ...shot.map.columns, ...shot.map.rows.flatMap((row) => row.cells), shot.caption];
      for (const word of labels.join(" ").split(/\s+/).filter(Boolean)) expect(text).toContain(word);
      if (shot.layout && shot.caption) expect(shot.layout.caption.length).toBeGreaterThan(0);
      const sizes = [...markup.matchAll(/font-size(?:="|:)([\d.]+)/g)].map((match) => Number(match[1]));
      expect(sizes.length).toBeGreaterThan(0);
      expect(Math.min(...sizes)).toBeGreaterThanOrEqual(28);
    });
  }

  it("places each graph node where the pipeline laid it out", () => {
    const markup = still(graph, graph.frames - 1);
    for (const node of graph.layout!.nodes) {
      expect(markup).toContain(`x="${node.x - node.width / 2}" y="${node.y - node.height / 2}" width="${node.width}" height="${node.height}"`);
    }
  });

  it("draws a graph edge once both of its nodes are shown", () => {
    for (const [index, edge] of graph.layout!.edges.entries()) {
      const shown = Math.max(graph.reveals[edge.source], graph.reveals[edge.target]);
      const offsetAt = (frame: number) =>
        Number(still(graph, frame).match(new RegExp(`data-edge="${index}"[^>]*stroke-dashoffset="([\\d.e-]+)"`))![1]);
      if (shown > 0) expect(offsetAt(shown - 1)).toBe(1);
      expect(offsetAt(shown + 60)).toBe(0);
    }
  });

  it("joins each step to the next once the next is shown", () => {
    const drawnAt = (frame: number, edge: number) =>
      Number(still(steps, frame).match(new RegExp(`data-edge="${edge}"[^>]*scaleX\\(([\\d.e-]+)\\)`))![1]);
    expect(drawnAt(119, 0)).toBe(0);
    expect(drawnAt(180, 0)).toBe(1);
    expect(drawnAt(239, 1)).toBe(0);
    expect(drawnAt(300, 1)).toBe(1);
  });
});

// The video's chain of concepts on the third cycle's concept: two earlier concepts, its own, six later.
const [chain] = (chainFixture as RenderProps).shots as MapShot[];
const edgeOffset = (frame: number, edge: number) =>
  Number(still(chain, frame).match(new RegExp(`data-edge="${edge}"[^>]*stroke-dashoffset="([\\d.e-]+)"`))![1]);

describe("MapView with the chain of concepts", () => {
  it("shows the earlier concepts and their edge drawn from the shot's first frame", () => {
    expect(chain.layout?.nodes).toHaveLength(9);
    expect(opacityOf(still(chain, 0), 0)).toBe(1);
    expect(opacityOf(still(chain, 0), 1)).toBe(1);
    expect(edgeOffset(0, 0)).toBe(0);
  });

  it("reveals this cycle's concept as its narration starts", () => {
    expect(opacityOf(still(chain, 0), 2)).toBe(0);
    expect(opacityOf(still(chain, 45), 2)).toBeGreaterThan(0.95);
    expect(edgeOffset(60, 1)).toBe(0);
  });

  it("never shows a later concept or an edge into one", () => {
    const last = still(chain, chain.frames - 1);
    for (let part = 3; part < 9; part += 1) expect(opacityOf(last, part)).toBe(0);
    for (let edge = 2; edge < 8; edge += 1) expect(edgeOffset(chain.frames - 1, edge)).toBe(1);
  });

  it("draws every label of the chain at 28 px or more", () => {
    const sizes = [...still(chain, 0).matchAll(/font-size(?:="|:)([\d.]+)/g)].map((match) => Number(match[1]));
    expect(sizes.length).toBeGreaterThan(0);
    expect(Math.min(...sizes)).toBeGreaterThanOrEqual(28);
  });
});
