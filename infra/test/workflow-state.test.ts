// CloudFormation templates are untyped JSON, so these tests read them loosely.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { describe, expect, it } from "vitest";
import { allStates, definition, synthesize } from "./helpers.js";

const machine = definition(synthesize());
const states = Object.fromEntries(allStates(machine.States));

// What the state may carry: ids, S3 keys and prefixes, and chunk ranges. Never the plan, a script,
// the document's text or a dictionary of visuals.
const IDS_AND_KEYS = new Set([
  "document_key",
  "document_id",
  "text_key",
  "plan_key",
  "video_id",
  "video_ids",
  "script_key",
  "timing_key",
  "audio_prefix",
  "layout_key",
  "render_props_key",
  "chunks",
]);

/** Every JSONPath a state reads or writes, from its paths, selectors and parameters. */
function paths(state: Record<string, any>): string[] {
  const found = ["InputPath", "OutputPath", "ResultPath", "ItemsPath"]
    .map((field) => state[field])
    .filter((path): path is string => typeof path === "string");
  const visit = (value: unknown) => {
    if (!value || typeof value !== "object") return;
    for (const [key, inner] of Object.entries(value)) {
      if (key.endsWith(".$") && typeof inner === "string") found.push(inner);
      else visit(inner);
    }
  };
  for (const field of ["Parameters", "ItemSelector", "ResultSelector"]) visit(state[field]);
  return found;
}

describe("AC-workflow-ids-only", () => {
  it("reads and writes only ids, keys and chunk ranges anywhere in the workflow", () => {
    for (const [name, state] of Object.entries(states)) {
      for (const path of paths(state)) {
        // The item a Map hands each iteration: a video id or a chunk range.
        if (path === "$$.Map.Item.Value") continue;
        const field = /^\$(?:\[\d\])?\.([a-z_]+)$/.exec(path)?.[1];
        expect(field, `${name} reads ${path}`).toBeDefined();
        expect(IDS_AND_KEYS.has(field!), `${name} reads ${path}`).toBe(true);
      }
    }
  });

  it("gives each video only the document's keys and its own id", () => {
    expect(states.Videos.ItemSelector).toEqual({
      "document_key.$": "$.document_key",
      "document_id.$": "$.document_id",
      "text_key.$": "$.text_key",
      "plan_key.$": "$.plan_key",
      "video_id.$": "$$.Map.Item.Value",
    });
    // The finished videos' records live in S3, so the execution's output stays the plan's ids.
    expect(states.Videos.ResultPath).toBeNull();
  });

  it("joins Narrate and Map layout into one object of keys for Assemble", () => {
    expect(states.NarrateAndMaps.ResultSelector).toEqual({
      "video_id.$": "$[0].video_id",
      "script_key.$": "$[0].script_key",
      "timing_key.$": "$[0].timing_key",
      "audio_prefix.$": "$[0].audio_prefix",
      "layout_key.$": "$[1].layout_key",
    });
  });

  it("gives each render one chunk range and the props key, and keeps none of their returns", () => {
    expect(states.Chunks.ItemSelector).toEqual({
      "video_id.$": "$.video_id",
      "render_props_key.$": "$.render_props_key",
      "chunk.$": "$$.Map.Item.Value",
    });
    expect(states.Chunks.ResultPath).toBeNull();
  });

  it("gives Concat the video, its props key and the same chunk ranges", () => {
    expect(states.Concat.Parameters).toEqual({
      "video_id.$": "$.video_id",
      "render_props_key.$": "$.render_props_key",
      "chunks.$": "$.chunks",
    });
  });

  it("passes the Choice's input on untouched", () => {
    for (const field of ["Output", "Assign", "Arguments"]) {
      expect(states.Ingest[field], field).toBeUndefined();
    }
  });
});
