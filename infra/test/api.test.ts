// CloudFormation templates are untyped JSON, so these tests read them loosely.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { functionsByHandler, synthesize } from "./helpers.js";

const template = synthesize();
const api = functionsByHandler(template)["video_guide.api.handler"];

function apiStatements(): { Action: string | string[]; Resource: any; Condition?: any }[] {
  const role = api.Role["Fn::GetAtt"][0];
  return Object.values(template.findResources("AWS::IAM::Policy"))
    .filter((policy) => policy.Properties.Roles.some((ref: { Ref: string }) => ref.Ref === role))
    .flatMap((policy) => policy.Properties.PolicyDocument.Statement);
}

function actions(): string[] {
  return apiStatements().flatMap((statement) => statement.Action);
}

function resourcesOf(action: string): string {
  return JSON.stringify(
    apiStatements()
      .filter((statement) => ([] as string[]).concat(statement.Action).includes(action))
      .map((statement) => statement.Resource),
  );
}

describe("API", () => {
  it("is reachable through a function URL, because the code is checked inside", () => {
    template.hasResourceProperties("AWS::Lambda::Url", { AuthType: "NONE" });
    expect(Object.keys(template.findOutputs("ApiUrl"))).toEqual(["ApiUrl"]);
  });

  it("generates the access code, so no value is in the template", () => {
    template.hasResourceProperties("AWS::SecretsManager::Secret", {
      Name: "VideoGuide-AccessCode",
      GenerateSecretString: { ExcludePunctuation: true, PasswordLength: 24 },
    });
    const [secret] = Object.values(template.findResources("AWS::SecretsManager::Secret"));
    expect(secret.Properties.SecretString).toBeUndefined();
    expect(api.Environment.Variables.ACCESS_CODE_SECRET).toEqual({ Ref: expect.any(String) });
  });

  it("holds the daily cap and what it needs to start the workflow", () => {
    expect(Number(api.Environment.Variables.DAILY_GENERATION_CAP)).toBeGreaterThan(0);
    expect(api.Environment.Variables.WORKFLOW_ARN).toBeDefined();
    expect(api.Environment.Variables.BUCKET).toBeDefined();
  });

  it("holds only the permissions its routes use", () => {
    expect(actions().sort()).toEqual(
      [
        "s3:GetObject",
        "s3:ListBucket",
        "s3:PutObject",
        "secretsmanager:GetSecretValue",
        "states:DescribeExecution",
        "states:GetExecutionHistory",
        "states:ListExecutions",
        "states:StartExecution",
      ].sort(),
    );
  });

  it("writes only uploads, and reads only finished videos and their records", () => {
    expect(resourcesOf("s3:PutObject")).toContain("/uploads/*");
    expect(resourcesOf("s3:GetObject")).toContain("/videos/*/metadata.json");
    expect(resourcesOf("s3:GetObject")).toContain("/videos/*/video.mp4");
    // The stages' fragments, which the API merges into a video's record.
    expect(resourcesOf("s3:GetObject")).toContain('"/videos/*/meta/*.json"');
    expect(resourcesOf("s3:GetObject")).toContain('"/documents/*/meta/*.json"');
    expect(resourcesOf("s3:GetObject")).not.toContain('"/documents/*"');
    expect(resourcesOf("s3:GetObject")).not.toContain("/uploads/");
    expect(resourcesOf("s3:GetObject")).not.toContain("/costs/");
  });

  it("lists only the prefixes it looks in", () => {
    const [list] = apiStatements().filter((statement) => statement.Action === "s3:ListBucket");
    // costs/ holds the spend records it adds up for each video; a document's fragments say how far
    // its generation is.
    expect(list.Condition).toEqual({
      StringLike: { "s3:prefix": ["uploads/*", "videos/*", "costs/*", "documents/*/meta/*"] },
    });
  });

  it("reads only the access code, and touches only its own workflow", () => {
    expect(resourcesOf("secretsmanager:GetSecretValue")).not.toContain('"*"');
    expect(resourcesOf("states:StartExecution")).not.toContain("*");
    expect(resourcesOf("states:DescribeExecution")).toContain("VideoGuide-Workflow:*");
  });

  it("lets a browser post an upload straight to the bucket", () => {
    const [bucket] = Object.values(template.findResources("AWS::S3::Bucket"));
    expect(bucket.Properties.CorsConfiguration.CorsRules[0].AllowedMethods).toEqual(["POST"]);
  });
});

describe("policies for the API", () => {
  const load = (name: string): any[] =>
    JSON.parse(readFileSync(new URL(`../iam/${name}.json`, import.meta.url), "utf8")).Statement;
  const allowing = (statements: any[], action: string) =>
    statements.filter((statement) => ([] as string[]).concat(statement.Action).includes(action));

  it.each(actions().filter((action) => !action.startsWith("s3:")))(
    "the boundary lets stack roles use %s",
    (action) => {
      expect(allowing(load("video-guide-boundary"), action).length).toBe(1);
    },
  );

  it("the boundary lets the key behind the secret decrypt it, and for nothing else", () => {
    const [key] = allowing(load("video-guide-boundary"), "kms:Decrypt");
    expect(key.Condition.StringEquals["kms:ViaService"]).toBe("secretsmanager.us-west-2.amazonaws.com");
  });

  it("the operator manages the secret by name, and cannot read its value", () => {
    const operator = load("video-guide-operator");
    expect(allowing(operator, "secretsmanager:GetSecretValue")).toEqual([]);
    const [create] = allowing(operator, "secretsmanager:CreateSecret");
    expect(create.Resource).toMatch(/:secret:VideoGuide\*$/);
    expect(allowing(operator, "secretsmanager:GetRandomPassword").length).toBe(1);
  });
});
