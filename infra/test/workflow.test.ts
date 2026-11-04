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
      ["Extract", "Illustrate", "Maps", "Narrate", "Plan", "Render", "Script", "StoreMetadata"].sort(),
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

  it("orders the steps of a video so each has what it reads", () => {
    const map = Object.values(machine.States as Record<string, any>).find((s) => s.Type === "Map");
    const order: string[] = [];
    let current: string | undefined = map.ItemProcessor.StartAt;
    while (current) {
      order.push(current);
      current = map.ItemProcessor.States[current].Next;
    }
    expect(order).toEqual(["Script", "Illustrate", "Maps", "Narrate", "Render", "StoreMetadata"]);
  });
});
