// CloudFormation templates are untyped JSON, so these tests read them loosely.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { describe, expect, it } from "vitest";
import { allStates, definition, functionsByHandler, synthesize, tasks } from "./helpers.js";
import { REGION } from "../lib/video-guide-stack.js";

const template = synthesize();
const machine = definition(template);
const allTasks = tasks(machine.States);

describe("AC-infra-workflow", () => {
  it("targets the agreed region with a Standard workflow", () => {
    expect(REGION).toBe("us-west-2");
    template.hasResourceProperties("AWS::StepFunctions::StateMachine", {
      StateMachineType: "STANDARD",
      StateMachineName: "VideoGuide-Workflow",
    });
  });

  it("gives the workflow an overall time limit", () => {
    expect(machine.TimeoutSeconds).toBeGreaterThan(0);
  });

  it("gives every task bounded retries with backoff", () => {
    for (const [name, task] of allTasks) {
      const retrying = (task.Retry as Record<string, any>[]).filter((rule) => rule.MaxAttempts > 0);
      expect(retrying.length, name).toBeGreaterThan(0);
      for (const rule of retrying) {
        expect(rule.MaxAttempts, name).toBeLessThanOrEqual(6);
        expect(rule.BackoffRate, name).toBeGreaterThan(1);
      }
    }
  });

  it("waits longer for throttling, with jitter, before the general retry", () => {
    for (const [name, task] of allTasks) {
      const rules = task.Retry as Record<string, any>[];
      const throttling = rules.findIndex((rule) => rule.ErrorEquals.includes("ThrottlingException"));
      const general = rules.findIndex((rule) => rule.ErrorEquals.includes("States.ALL"));
      expect(throttling, name).toBeGreaterThanOrEqual(0);
      expect(throttling, name).toBeLessThan(general);
      expect(rules[throttling].IntervalSeconds, name).toBeGreaterThan(rules[general].IntervalSeconds);
      expect(rules[throttling].JitterStrategy, name).toBe("FULL");
    }
  });
});

describe("AC-workflow-shape", () => {
  const states = machine.States as Record<string, any>;
  const videos = states.Videos;
  const perVideo = videos?.ItemProcessor;
  const sequence = (graph: { StartAt: string; States: Record<string, any> }) => {
    const order: string[] = [];
    for (let current: string | undefined = graph.StartAt; current; current = graph.States[current].Next) {
      order.push(current);
    }
    return order;
  };

  it("runs exactly the stages of the approved flow, with no StoreMetadata", () => {
    expect(allTasks.map(([name]) => name).sort()).toEqual(
      [
        "Concat",
        "IngestDocx",
        "IngestPdf",
        "IngestText",
        "Maps",
        "Narrate",
        "Plan",
        "Render",
        "RenderProps",
        "Sanitize",
        "Script",
      ].sort(),
    );
    expect(allStates(states).map(([name]) => name)).not.toContain("StoreMetadata");
    const handlers = Object.keys(functionsByHandler(template));
    expect(handlers).not.toContain("video_guide.handlers.steps.store_metadata");
    expect(handlers).not.toContain("video_guide.handlers.steps.extract");
  });

  it("starts with a Choice on the document's extension, in any case", () => {
    expect(machine.StartAt).toBe("Ingest");
    const ingest = states.Ingest;
    expect(ingest.Type).toBe("Choice");
    // JSONPath string matching is case-sensitive, so the Choice compares in JSONata, lowercased.
    expect(ingest.QueryLanguage).toBe("JSONata");
    const branches = Object.fromEntries(
      (ingest.Choices as Record<string, any>[]).map((choice) => [choice.Next, choice.Condition as string]),
    );
    expect(Object.keys(branches).sort()).toEqual(["IngestDocx", "IngestPdf", "IngestText"]);
    const compared = (condition: string) =>
      [...condition.matchAll(/\$substring\(\$lowercase\(\$states\.input\.document_key\), -(\d)\) = '([^']+)'/g)].map(
        ([, length, extension]) => {
          expect(extension.length, extension).toBe(Number(length));
          return extension;
        },
      );
    expect(compared(branches.IngestText)).toEqual([".txt", ".md"]);
    expect(compared(branches.IngestPdf)).toEqual([".pdf"]);
    expect(compared(branches.IngestDocx)).toEqual([".docx"]);
  });

  it("rejects any other extension with a cause the API can show", () => {
    const rejected = machine.States[machine.States.Ingest.Default];
    expect(rejected.Type).toBe("Fail");
    expect(rejected.Error).toBe("DocumentRejected");
    // The API shows the errorMessage of a DocumentRejected cause; extract.FORMATS says the same.
    expect(JSON.parse(rejected.Cause)).toEqual({ errorMessage: "Upload a PDF, TXT or MD file." });
  });

  it("joins every ingest branch into one sanitize step, then plans", () => {
    for (const branch of ["IngestText", "IngestPdf", "IngestDocx"]) {
      expect(states[branch].Next, branch).toBe("Sanitize");
    }
    expect(states.Sanitize.Next).toBe("Plan");
    expect(states.Plan.Next).toBe("Videos");
    expect(videos.End).toBe(true);
  });

  it("runs the videos in an inline Map over the plan's ids, with limited concurrency", () => {
    expect(videos.Type).toBe("Map");
    expect(videos.ItemsPath).toBe("$.video_ids");
    expect(videos.MaxConcurrency).toBe(2);
    expect(perVideo.ProcessorConfig?.Mode ?? "INLINE").toBe("INLINE");
  });

  it("runs Script, Narrate beside Map layout, Assemble, the chunks and Concat for each video", () => {
    expect(sequence(perVideo)).toEqual(["Script", "NarrateAndMaps", "RenderProps", "Chunks", "Concat"]);
    const parallel = perVideo.States.NarrateAndMaps;
    expect(parallel.Type).toBe("Parallel");
    expect((parallel.Branches as any[]).map(sequence)).toEqual([["Narrate"], ["Maps"]]);
    expect(perVideo.States.Concat.End).toBe(true);
  });

  it("renders the chunks in an inline Map, bounded with the videos inside the account's Lambda concurrency", () => {
    const chunks = perVideo.States.Chunks;
    expect(chunks.Type).toBe("Map");
    expect(chunks.ItemsPath).toBe("$.chunks");
    expect(chunks.ItemProcessor.ProcessorConfig?.Mode ?? "INLINE").toBe("INLINE");
    expect(sequence(chunks.ItemProcessor)).toEqual(["Render"]);
    expect(chunks.MaxConcurrency).toBe(4);
    // docs/PERFORMANCE.md: render Lambdas at once stay under a new account's 10, leaving room for the others.
    expect(videos.MaxConcurrency * chunks.MaxConcurrency).toBeLessThanOrEqual(8);
  });

  it("never retries a failure that a retry cannot fix, a StageError included", () => {
    for (const [name, task] of allTasks) {
      const first = (task.Retry as Record<string, any>[])[0];
      expect(first.ErrorEquals, name).toEqual(
        expect.arrayContaining(["SpendLimitExceeded", "DocumentRejected", "StageError", "ChunkMissing"]),
      );
      expect(first.MaxAttempts, name).toBe(0);
    }
  });

  it("retries a rejected script, on purpose", () => {
    // ScriptRejected is not final: each attempt writes a new script, and on the real bench a
    // fresh attempt usually passed where one had failed on a quote. Only the general rule retries it.
    for (const [name, task] of allTasks) {
      const rules = task.Retry as Record<string, any>[];
      const stops = rules.filter((rule) => rule.MaxAttempts === 0).flatMap((rule) => rule.ErrorEquals);
      expect(stops, name).not.toContain("ScriptRejected");
    }
  });

  it("runs Concat on the Render image, sized for the join", () => {
    const functions = functionsByHandler(template);
    const concat = functions["video/lambda/concat.handler"];
    const render = functions["video/lambda/render.handler"];
    expect(concat, "Concat function").toBeDefined();
    expect(concat.Code.ImageUri).toEqual(render.Code.ImageUri);
    expect(concat.MemorySize).toBe(1024);
    expect(concat.Timeout).toBe(300);
    expect(concat.EphemeralStorage.Size).toBe(2048);
    expect(concat.LoggingConfig.LogGroup).toBeDefined();
    expect(concat.LoggingConfig.LogGroup).not.toEqual(render.LoggingConfig.LogGroup);
    expect(Object.keys(concat.Environment.Variables).sort()).toEqual(["BUCKET", "SPEND_LIMIT_USD"]);
  });
});

describe("AC-render-no-timeout-retry", () => {
  // Step Functions reports a Lambda that runs out of time as Sandbox.Timedout (concepts-error-handling, "Error names").
  const stopsTimeout = (task: Record<string, any>) => {
    const rules = task.Retry as Record<string, any>[];
    const stop = rules.findIndex((rule) => rule.ErrorEquals.includes("Sandbox.Timedout"));
    const general = rules.findIndex((rule) => rule.ErrorEquals.includes("States.ALL"));
    return stop >= 0 && stop < general && rules[stop].MaxAttempts === 0;
  };

  it("does not retry the Render step when its Lambda times out", () => {
    const [, render] = allTasks.find(([name]) => name === "Render")!;
    expect(stopsTimeout(render)).toBe(true);
  });

  it("keeps the other Render retries", () => {
    const [, render] = allTasks.find(([name]) => name === "Render")!;
    const rules = render.Retry as Record<string, any>[];
    const general = rules.find((rule) => rule.ErrorEquals.includes("States.ALL"));
    const throttling = rules.find((rule) => rule.ErrorEquals.includes("ThrottlingException"));
    expect(general?.MaxAttempts).toBe(3);
    expect(throttling?.MaxAttempts).toBe(4);
  });

  // video/lambda/guarded.mjs cancels Render and Concat before their timeout and fails as DeadlineReached.
  const stopsDeadline = (task: Record<string, any>) => {
    const rules = task.Retry as Record<string, any>[];
    const stop = rules.findIndex((rule) => rule.ErrorEquals.includes("DeadlineReached"));
    const general = rules.findIndex((rule) => rule.ErrorEquals.includes("States.ALL"));
    return stop >= 0 && stop < general && rules[stop].MaxAttempts === 0;
  };

  it("does not retry Render or Concat when the guard cancels them at their deadline", () => {
    for (const name of ["Render", "Concat"]) {
      const [, task] = allTasks.find(([found]) => found === name)!;
      expect(stopsDeadline(task), name).toBe(true);
    }
  });

  it("leaves the timeout retry of the other steps unchanged", () => {
    for (const [name, task] of allTasks.filter(([name]) => name !== "Render")) {
      expect(stopsTimeout(task), name).toBe(false);
    }
  });
});
