import { App } from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import { describe, expect, it } from "vitest";
import { REGION, VideoGuideStack } from "../lib/video-guide-stack.js";

describe("VideoGuideStack", () => {
  it("synthesizes a template for the agreed region", () => {
    const stack = new VideoGuideStack(new App(), "Test", { env: { region: REGION } });

    expect(stack.region).toBe("us-west-2");
    expect(Template.fromStack(stack).toJSON()).toBeTypeOf("object");
  });
});
