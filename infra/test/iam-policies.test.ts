import { readFileSync } from "node:fs";
import { Template } from "aws-cdk-lib/assertions";
import { describe, expect, it } from "vitest";

type Statement = {
  Effect: string;
  Action: string | string[];
  Resource: string | string[];
  Condition?: Record<string, Record<string, unknown>>;
};

const load = (name: string): Statement[] =>
  JSON.parse(readFileSync(new URL(`../iam/${name}.json`, import.meta.url), "utf8")).Statement;
const list = (value: string | string[]) => (Array.isArray(value) ? value : [value]);
const allows = (statements: Statement[], action: string) =>
  statements.filter((s) => s.Effect === "Allow" && list(s.Action).includes(action));

const operator = load("video-guide-operator");
const boundary = load("video-guide-boundary");
const firstInvocation = load("video-guide-first-invocation");
const actions = (statements: Statement[]) => statements.flatMap((s) => list(s.Action));

describe.each([
  ["video-guide-operator", operator],
  ["video-guide-boundary", boundary],
  ["video-guide-first-invocation", firstInvocation],
])("%s", (name, statements) => {
  it("fits the managed policy size limit", () => {
    const text = readFileSync(new URL(`../iam/${name}.json`, import.meta.url), "utf8");
    expect(text.replace(/\s/g, "").length).toBeLessThanOrEqual(6144);
  });

  it("never allows every action of everything", () => {
    for (const statement of statements) {
      expect(list(statement.Action)).not.toContain("*");
      expect(list(statement.Action)).not.toContain("iam:*");
      expect(list(statement.Action)).not.toContain("sts:*");
    }
  });

  it("uses no wildcard on IAM or STS actions", () => {
    const sensitive = actions(statements).filter((a) => /^(iam|sts):/.test(a));
    expect(sensitive.filter((a) => a.includes("*"))).toEqual([]);
  });

  it("names no real account", () => {
    expect(JSON.stringify(statements)).not.toMatch(/\d{12}/);
  });
});

describe("boundary policy", () => {
  it("gives stack roles no way to change IAM or assume roles", () => {
    expect(actions(boundary).filter((a) => /^(iam|sts):/.test(a))).toEqual([]);
  });
});

describe("first invocation policy", () => {
  it("subscribes only to the Claude model, and fails closed without a product id", () => {
    const [subscribe] = allows(firstInvocation, "aws-marketplace:Subscribe");
    expect(list(subscribe.Action)).toEqual(["aws-marketplace:Subscribe"]);
    expect(subscribe.Condition).toEqual({
      "ForAllValues:StringEquals": { "aws-marketplace:ProductId": ["prod-pjfguoisodbd6"] },
      Null: { "aws-marketplace:ProductId": "false" },
    });
  });

  it("cannot cancel the subscriptions of other projects", () => {
    expect(actions(firstInvocation)).not.toContain("aws-marketplace:Unsubscribe");
  });
});

describe("operator policy", () => {
  it("cannot assume any role, including the CDK bootstrap roles", () => {
    expect(actions(operator).filter((a) => a.startsWith("sts:"))).toEqual([]);
  });

  it("holds no Marketplace access, which only the temporary policy grants", () => {
    expect(actions(operator).filter((a) => a.startsWith("aws-marketplace:"))).toEqual([]);
  });

  it("publishes only to the bootstrap assets of this project", () => {
    const [publish] = allows(operator, "s3:PutObject");
    expect(publish.Resource).toEqual([
      "arn:aws:s3:::cdk-videoguide-assets-ACCOUNT_ID-us-west-2",
      "arn:aws:s3:::cdk-videoguide-assets-ACCOUNT_ID-us-west-2/*",
    ]);
    expect(JSON.stringify(operator)).not.toContain("hnb659fds");
    expect(JSON.stringify(operator)).not.toContain("s3:PutObject*");
  });

  it("creates and changes product roles only with the boundary attached", () => {
    for (const action of ["iam:CreateRole", "iam:PutRolePolicy", "iam:AttachRolePolicy"]) {
      const product = allows(operator, action).filter((s) =>
        list(s.Resource).some((r) => r.includes(":role/VideoGuide")),
      );
      expect(product.length).toBe(1);
      expect(product[0].Condition?.StringEquals?.["iam:PermissionsBoundary"]).toContain(
        "policy/video-guide-boundary",
      );
    }
  });

  it("passes only product roles, and only to the services that use them", () => {
    const [pass] = allows(operator, "iam:PassRole");
    expect(list(pass.Resource).every((r) => r.includes(":role/VideoGuide"))).toBe(true);
    expect(pass.Condition?.StringEquals?.["iam:PassedToService"]).toEqual([
      "lambda.amazonaws.com",
      "states.amazonaws.com",
    ]);
  });

  it("cannot edit its own policies or remove a boundary", () => {
    for (const action of ["iam:CreatePolicyVersion", "iam:DeleteRolePermissionsBoundary"]) {
      expect(allows(operator, action)).toEqual([]);
    }
    const attach = allows(operator, "iam:AttachUserPolicy");
    expect(attach).toEqual([]);
  });

  it("changes IAM only on product roles, so no unbounded role can be written", () => {
    for (const statement of operator) {
      if (list(statement.Action).some((action) => action.startsWith("iam:"))) {
        for (const resource of list(statement.Resource)) {
          expect(resource).toMatch(/:role\/VideoGuide\*$/);
        }
      }
    }
  });

  it("changes stacks only under the project names", () => {
    const [stacks] = allows(operator, "cloudformation:DeleteStack");
    for (const resource of list(stacks.Resource)) {
      expect(resource).toMatch(/:stack\/VideoGuide\*\/\*$/);
    }
  });

  it("invokes only the chosen models", () => {
    const resources = allows(operator, "bedrock:InvokeModel").flatMap((s) => list(s.Resource));
    expect(resources.some((r) => r.includes("anthropic.claude-sonnet-5-5"))).toBe(true);
    expect(resources.some((r) => r.includes("stability.stable-image-core-v1:1"))).toBe(true);
    expect(resources.every((r) => !r.endsWith("foundation-model/*") && r !== "*")).toBe(true);
    expect(resources.every((r) => !r.includes("bedrock:*"))).toBe(true);
  });
});

describe("spike stack", () => {
  it("deploys with the current credentials, with the boundary on every role", async () => {
    const cdkJson = JSON.parse(readFileSync(new URL("../cdk.json", import.meta.url), "utf8"));
    process.env.CDK_CONTEXT_JSON = JSON.stringify(cdkJson.context);
    const { stack } = await import("../spike/render-app.js");

    const template = Template.fromStack(stack).toJSON();
    const roles = Object.values(
      template.Resources as Record<string, { Type: string; Properties: Record<string, unknown> }>,
    ).filter((r) => r.Type === "AWS::IAM::Role");

    expect(roles.length).toBeGreaterThan(0);
    for (const role of roles) {
      expect(JSON.stringify(role.Properties.PermissionsBoundary)).toContain(
        "policy/video-guide-boundary",
      );
    }
    expect(JSON.stringify(template)).toContain("cdk-videoguide-container-assets");
    expect(JSON.stringify(template)).not.toContain("hnb659fds");
    expect(cdkJson.toolkitStackName).toBe("CDKToolkit-videoguide");
    expect(JSON.stringify(template)).not.toContain("BootstrapVersion");
  });
});
