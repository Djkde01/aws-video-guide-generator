import { describe, expect, it } from "vitest";
import { functionsByHandler, type Statement, statements, synthesize } from "./helpers.js";

const template = synthesize();

function actions(statement: { Action: string | string[] }): string[] {
  return ([] as string[]).concat(statement.Action);
}

function roleStatements(handler: string) {
  const role = functionsByHandler(template)[handler].Role["Fn::GetAtt"][0];
  return Object.values(template.findResources("AWS::IAM::Policy"))
    .filter((policy) => policy.Properties.Roles.some((ref: { Ref: string }) => ref.Ref === role))
    .flatMap((policy) => policy.Properties.PolicyDocument.Statement as { Action: string | string[]; Resource: unknown }[]);
}

describe("AC-infra-secure", () => {
  it("blocks public access on the bucket and requires TLS", () => {
    template.hasResourceProperties("AWS::S3::Bucket", {
      PublicAccessBlockConfiguration: {
        BlockPublicAcls: true,
        BlockPublicPolicy: true,
        IgnorePublicAcls: true,
        RestrictPublicBuckets: true,
      },
    });
    const policies = Object.values(template.findResources("AWS::S3::BucketPolicy"));
    expect(JSON.stringify(policies)).toContain("aws:SecureTransport");
  });

  it("gives no role a wildcard action", () => {
    expect(Object.values(functionsByHandler(template)).length).toBe(12);
    const bucketPolicies = Object.values(template.findResources("AWS::S3::BucketPolicy")).flatMap(
      (policy) => policy.Properties.PolicyDocument.Statement as Statement[],
    );
    const allowed = [...statements(template), ...bucketPolicies].filter((s) => s.Effect === "Allow");
    expect(allowed.length).toBeGreaterThan(0);
    for (const statement of allowed) {
      for (const action of actions(statement)) {
        expect(action).not.toContain("*");
      }
    }
  });

  it("adds no custom resource that could empty the bucket", () => {
    expect(Object.keys(template.findResources("Custom::S3AutoDeleteObjects"))).toEqual([]);
  });

  it("uses a wildcard resource only where the service has no resource to name", () => {
    for (const statement of statements(template)) {
      if (statement.Resource !== "*") continue;
      expect(actions(statement)).toEqual(["polly:SynthesizeSpeech"]);
    }
  });

  it("gives each Lambda its own role", () => {
    const roles = Object.values(functionsByHandler(template)).map((fn) => fn.Role["Fn::GetAtt"][0]);
    expect(new Set(roles).size).toBe(roles.length);
  });

  it("allows each model only to the step that calls it", () => {
    const models = (step: string) =>
      JSON.stringify(roleStatements(`video_guide.handlers.steps.${step}`).filter((s) => actions(s).includes("bedrock:InvokeModel")));
    expect(models("plan")).toContain("mistral.mistral-large-3-675b-instruct");
    expect(models("script")).toContain("mistral.mistral-large-3-675b-instruct");
    // Scenes are drawn as vectors, so no step calls an image model.
    expect(JSON.stringify(template.toJSON()).includes("stability."), "an image model in the stack").toBe(false);
    expect(Object.keys(functionsByHandler(template))).not.toContain("video_guide.handlers.steps.illustrate");
    for (const step of ["ingest_text", "ingest_pdf", "ingest_docx", "sanitize", "maps", "narrate", "render_props"]) {
      expect(models(step), step).toBe("[]");
    }
  });

  it("scopes object access to prefixes, never the whole bucket", () => {
    for (const handler of Object.keys(functionsByHandler(template))) {
      for (const statement of roleStatements(handler)) {
        if (!actions(statement).some((action) => action.endsWith("Object"))) continue;
        const text = JSON.stringify(statement.Resource);
        expect(text, handler).toMatch(/\/(uploads|documents|videos|costs)\/\*/);
      }
    }
  });
});
