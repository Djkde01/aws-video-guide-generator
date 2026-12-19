import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { CardView } from "../src/cards";
import type { Card } from "../src/props";

const FPS = 30;
const empty = { title: "", subtitle: "", text: "", bullets: [], sections: [], numbers: [], source: "" };
const CARDS: Record<Card["template"], Card> = {
  statement: { ...empty, template: "statement", text: "La evidencia automática evita errores humanos." },
  hierarchy: {
    ...empty,
    template: "hierarchy",
    title: "Falta de claridad",
    subtitle: "Un problema común",
    text: "Los acuerdos verbales se olvidan.",
    bullets: ["Criterios dispersos", "Sin evidencia clara"],
  },
  sections: {
    ...empty,
    template: "sections",
    title: "Planificar primero",
    sections: [
      { heading: "Criterios", text: "El filtro responde en menos de un segundo." },
      { heading: "Tareas", text: "Crear la función de búsqueda." },
    ],
  },
  number: { ...empty, template: "number", numbers: [{ value: "40 %", label: "menos errores" }] },
  comparison: {
    ...empty,
    template: "comparison",
    numbers: [
      { value: "3 días", label: "antes" },
      { value: "1 día", label: "después" },
    ],
  },
  quote: { ...empty, template: "quote", text: "Tests are the specification.", source: "Way of Working" },
};
// The number of parts each template reveals, as card_steps counts them in the pipeline.
const PARTS: Record<Card["template"], number> = {
  statement: 1,
  hierarchy: 3,
  sections: 2,
  number: 1,
  comparison: 2,
  quote: 1,
};

const opacityOf = (markup: string, part: number) => {
  const match = markup.match(new RegExp(`data-part="${part}" style="opacity:([\\d.e-]+)`));
  if (!match) throw new Error(`part ${part} is not drawn`);
  return Number(match[1]);
};

describe("CardView", () => {
  for (const template of Object.keys(CARDS) as Card["template"][]) {
    it(`reveals each part of a ${template} card at its frame`, () => {
      const card = CARDS[template];
      const reveals = Array.from({ length: PARTS[template] }, (_, part) => 10 + part * 60);
      for (const [part, at] of reveals.entries()) {
        const before = renderToStaticMarkup(<CardView card={card} reveals={reveals} frame={at - 1} fps={FPS} />);
        const after = renderToStaticMarkup(<CardView card={card} reveals={reveals} frame={at + 45} fps={FPS} />);
        expect(opacityOf(before, part)).toBe(0);
        expect(opacityOf(after, part)).toBeGreaterThan(0.95);
      }
    });

    it(`shows every word of a ${template} card once all of it is revealed`, () => {
      const card = CARDS[template];
      const markup = renderToStaticMarkup(<CardView card={card} reveals={[0, 0, 0]} frame={600} fps={FPS} />);
      const text = markup.replace(/<[^>]+>/g, " ");
      const words = [card.title, card.subtitle, card.text, card.source, ...card.bullets]
        .concat(card.sections.flatMap((section) => [section.heading, section.text]))
        .concat(card.numbers.flatMap((number) => [number.value, number.label]))
        .join(" ")
        .split(/\s+/)
        .filter(Boolean);
      for (const word of words) expect(text).toContain(word);
    });
  }

  it("counts a plain integer up to its value, and shows a separated figure as written", () => {
    const counting = renderToStaticMarkup(<CardView card={CARDS.number} reveals={[0]} frame={4} fps={FPS} />);
    const done = renderToStaticMarkup(<CardView card={CARDS.number} reveals={[0]} frame={300} fps={FPS} />);
    const separated = { ...CARDS.number, numbers: [{ value: "1.200", label: "usuarios" }] };
    const early = renderToStaticMarkup(<CardView card={separated} reveals={[0]} frame={4} fps={FPS} />);
    expect(counting).not.toContain("40 %");
    expect(counting).toMatch(/>\d+ %</);
    expect(done).toContain(">40 %<");
    expect(early).toContain(">1.200<");
  });

  it("draws a quote's source right-aligned after a tilde", () => {
    const markup = renderToStaticMarkup(<CardView card={CARDS.quote} reveals={[0]} frame={300} fps={FPS} />);
    const source = markup.match(/<div style="([^"]*)">~ Way of Working<\/div>/);
    expect(source?.[1]).toContain("text-align:right");
    expect(markup).not.toContain("—");
  });
});
