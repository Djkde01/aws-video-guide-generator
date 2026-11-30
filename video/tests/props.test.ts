import { describe, expect, it } from "vitest";
import fixture from "../fixtures/anecdote.props.json";
import { metadataOf, type RenderProps } from "../src/props";

const props = fixture as RenderProps;

describe("render props", () => {
  it("sets the composition's length and size from the props", () => {
    expect(metadataOf({ ...props, durationInFrames: 1234 })).toEqual({
      durationInFrames: 1234,
      fps: 30,
      width: 1920,
      height: 1080,
    });
  });

  it("covers the whole composition with shots and audio, back to back", () => {
    for (const items of [props.shots, props.audio]) {
      let next = 0;
      for (const item of items) {
        expect(item.from).toBe(next);
        next += item.frames;
      }
      expect(next).toBe(props.durationInFrames);
    }
  });
});
