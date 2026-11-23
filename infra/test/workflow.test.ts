// CloudFormation templates are untyped JSON, so these tests read them loosely.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { describe, expect, it } from "vitest";
import { definition, synthesize, tasks } from "./helpers.js";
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
    expect(allTasks.map(([name]) => name).sort()).toEqual(
      ["Extract", "Maps", "Narrate", "Plan", "Render", "RenderProps", "Script", "StoreMetadata"].sort(),
    );
    for (const [name, task] of allTasks) {
      const retrying = (task.Retry as Record<string, any>[]).filter((rule) => rule.MaxAttempts > 0);
      expect(retrying.length, name).toBeGreaterThan(0);
      for (const rule of retrying) {
        expect(rule.MaxAttempts, name).toBeLessThanOrEqual(6);
        expect(rule.BackoffRate, name).toBeGreaterThan(1);
      }
    }
  });

  it("never retries a failure that a retry cannot fix", () => {
    for (const [name, task] of allTasks) {
      const first = (task.Retry as Record<string, any>[])[0];
      expect(first.ErrorEquals, name).toEqual(
        expect.arrayContaining(["SpendLimitExceeded", "DocumentRejected"]),
      );
      expect(first.MaxAttempts, name).toBe(0);
    }
  });

  it("runs the videos in an inline Map with limited concurrency", () => {
    const map = Object.values(machine.States as Record<string, any>).find((s) => s.Type === "Map");
    expect(map.MaxConcurrency).toBeGreaterThan(0);
    expect(map.MaxConcurrency).toBeLessThanOrEqual(5);
    expect(map.ItemProcessor.ProcessorConfig?.Mode ?? "INLINE").toBe("INLINE");
    expect(map.ItemsPath).toBe("$.videos");
  });

  it("gives each video the fields its steps read", () => {
    const map = Object.values(machine.States as Record<string, any>).find((s) => s.Type === "Map");
    const selector = map.ItemSelector ?? map.Parameters;
    expect(selector).toEqual({
      "document_key.$": "$.document_key",
      "document_id.$": "$.document_id",
      "text_key.$": "$.text_key",
      "video.$": "$$.Map.Item.Value",
    });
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

  it("orders the steps of a video so each has what it reads", () => {
    const map = Object.values(machine.States as Record<string, any>).find((s) => s.Type === "Map");
    const order: string[] = [];
    let current: string | undefined = map.ItemProcessor.StartAt;
    while (current) {
      order.push(current);
      current = map.ItemProcessor.States[current].Next;
    }
    expect(order).toEqual(["Script", "Narrate", "Maps", "RenderProps", "Render", "StoreMetadata"]);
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

  it("leaves the timeout retry of the other steps unchanged", () => {
    for (const [name, task] of allTasks.filter(([name]) => name !== "Render")) {
      expect(stopsTimeout(task), name).toBe(false);
    }
  });
});
