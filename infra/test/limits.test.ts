import { describe, expect, it } from "vitest";
import { functionsByHandler, synthesize } from "./helpers.js";

function planEnvironment(context: Record<string, unknown> = {}) {
  const plan = functionsByHandler(synthesize(context))["video_guide.handlers.steps.plan"];
  return plan.Environment.Variables as Record<string, string>;
}

describe("AC-infra-limits", () => {
  it("defaults to the agreed limits", () => {
    expect(planEnvironment()).toMatchObject({ MAX_VIDEOS: "5", MIN_MINUTES: "3", MAX_MINUTES: "10" });
  });

  it("uses the demo limits when the deployment asks for them", () => {
    expect(planEnvironment({ limits: "demo" })).toMatchObject({
      MAX_VIDEOS: "1",
      MIN_MINUTES: "3",
      MAX_MINUTES: "4",
    });
  });

  it("refuses an unknown set of limits", () => {
    expect(() => synthesize({ limits: "huge" })).toThrow(/huge/);
  });

  it("gives every step that spends the spend limit", () => {
    const functions = functionsByHandler(synthesize());
    for (const step of ["plan", "script", "illustrate", "narrate"]) {
      const variables = functions[`video_guide.handlers.steps.${step}`].Environment.Variables;
      expect(variables.SPEND_LIMIT_USD, step).toBe("49");
    }
  });

  it.each(["", "abc", "-1", "51", "490"])("refuses a spend limit of %j", (value) => {
    expect(() => synthesize({ spendLimitUsd: value })).toThrow(/spendLimitUsd/);
  });

  it("lets a redeploy pass the spend that is left", () => {
    const script = functionsByHandler(synthesize({ spendLimitUsd: 12 }))[
      "video_guide.handlers.steps.script"
    ];
    expect(script.Environment.Variables.SPEND_LIMIT_USD).toBe("12");
  });
});
