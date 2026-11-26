import { existsSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { definition, synthesize, tasks } from "./helpers.js";

// The progress page names the step the API reports, which is a task state's name. Its labels live
// in a JSON file both packages read, so the page cannot import from infra.
const labelsFile = new URL("../../web/src/upload/step-labels.json", import.meta.url);

describe("AC-web-step-labels", () => {
  it("labels every task state of the workflow, and no state it no longer has", () => {
    const states = [...new Set(tasks(definition(synthesize()).States).map(([name]) => name))].sort();
    expect(existsSync(labelsFile), "web/src/upload/step-labels.json").toBe(true);
    const labels = JSON.parse(readFileSync(labelsFile, "utf8")) as Record<string, string>;
    expect(Object.keys(labels).sort()).toEqual(states);
    for (const [state, label] of Object.entries(labels)) expect(label.trim(), state).not.toBe("");
  });
});
