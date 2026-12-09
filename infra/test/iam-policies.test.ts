// CloudFormation templates are untyped JSON, so these tests read them loosely.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { readFileSync } from "node:fs";
import { Template } from "aws-cdk-lib/assertions";
import { describe, expect, it } from "vitest";
import { functionsByHandler, synthesize } from "./helpers.js";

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
const actions = (statements: Statement[]) => statements.flatMap((s) => list(s.Action));

describe.each([
  ["video-guide-operator", operator],
  ["video-guide-boundary", boundary],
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

describe("operator policy", () => {
  it("cannot assume any role, including the CDK bootstrap roles", () => {
    expect(actions(operator).filter((a) => a.startsWith("sts:"))).toEqual([]);
  });

  it("holds no Marketplace access", () => {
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

  it.each([
    ["operator", operator],
    ["boundary", boundary],
  ])("lets the %s invoke only the chosen models", (_name, statements) => {
    const resources = allows(statements, "bedrock:InvokeModel").flatMap((s) => list(s.Resource));
    expect(resources.sort()).toEqual([
      "arn:aws:bedrock:us-west-2::foundation-model/mistral.mistral-large-3-675b-instruct",
    ]);
  });

  it.each([
    ["operator", operator],
    ["boundary", boundary],
  ])("grants the %s nothing on DynamoDB, which the stack does not use", (_name, statements) => {
    const granted = JSON.stringify(statements).toLowerCase();
    expect(granted).not.toContain("dynamodb");
  });
});

describe("the deployed stack", () => {
  it("deploys with the current credentials, with the boundary on every role", async () => {
    const cdkJson = JSON.parse(readFileSync(new URL("../cdk.json", import.meta.url), "utf8"));
    process.env.CDK_CONTEXT_JSON = JSON.stringify(cdkJson.context);
    const { stack } = await import("../bin/app.js");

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

// What each stack role may do in the media bucket: the keys it reads, the keys it writes, and the
// prefixes it lists. A pattern without a wildcard of its own covers everything under it.
const STEP = "video_guide.handlers.steps.";
const NONE = { get: [], put: [], list: [] };
const INGEST = { get: ["uploads/*"], put: ["documents/*/raw.txt"], list: [] };
const GRANTS: Record<string, { get: string[]; put: string[]; list: string[] }> = {
  [`${STEP}ingest_text`]: INGEST,
  [`${STEP}ingest_pdf`]: INGEST,
  // Rejects a Word file before reading it.
  [`${STEP}ingest_docx`]: NONE,
  [`${STEP}sanitize`]: {
    get: ["documents/*/raw.txt"],
    put: ["documents/*/text.txt", "documents/*/meta/ingest.json"],
    list: [],
  },
  [`${STEP}plan`]: {
    get: ["documents/*/text.txt"],
    put: ["documents/*/plan.json", "documents/*/meta/plan.json", "costs/*"],
    list: ["costs/*"],
  },
  [`${STEP}script`]: {
    get: ["documents/*/text.txt", "documents/*/plan.json"],
    put: ["videos/*/script.json", "videos/*/meta/script.json", "costs/*"],
    list: ["costs/*"],
  },
  [`${STEP}narrate`]: {
    get: ["videos/*/script.json"],
    put: ["videos/*/audio/*", "videos/*/timing.json", "videos/*/meta/narrate.json", "costs/*"],
    list: ["costs/*"],
  },
  [`${STEP}maps`]: {
    get: ["videos/*/script.json"],
    put: ["videos/*/layout.json", "videos/*/meta/layout.json"],
    list: [],
  },
  [`${STEP}render_props`]: {
    get: ["videos/*/script.json", "videos/*/timing.json", "videos/*/layout.json"],
    put: ["videos/*/render-props.json", "videos/*/meta/assemble.json"],
    list: [],
  },
  "video/lambda/render.handler": {
    get: ["videos/*/render-props.json"],
    put: ["videos/*/chunks/*", "costs/*"],
    list: ["costs/*"],
  },
  "video/lambda/concat.handler": {
    get: ["videos/*/render-props.json", "videos/*/chunks/*", "videos/*/audio/*"],
    put: ["videos/*/video.mp4", "videos/*/meta/concat.json", "costs/*"],
    // IAM cannot name the video being joined, so the listing is bounded to chunk prefixes.
    list: ["costs/*", "videos/*/chunks/*"],
  },
  "video_guide.api.handler": {
    get: ["videos/*/metadata.json", "videos/*/video.mp4", "videos/*/meta/*.json", "documents/*/meta/*.json"],
    put: ["uploads/*"],
    list: ["uploads/*", "videos/*", "costs/*", "documents/*/meta/*"],
  },
};

describe("stack roles", () => {
  const template = synthesize();
  const functions = functionsByHandler(template);
  const roleStatements = (handler: string): (Statement & { Resource: any })[] => {
    const role = functions[handler].Role["Fn::GetAtt"][0];
    return Object.values(template.findResources("AWS::IAM::Policy"))
      .filter((policy) => policy.Properties.Roles.some((ref: { Ref: string }) => ref.Ref === role))
      .flatMap((policy) => policy.Properties.PolicyDocument.Statement);
  };
  // The media bucket's ARN joined with "/<key pattern>".
  const keyOf = (resource: any): string => {
    const [bucket, suffix] = resource["Fn::Join"][1];
    expect(bucket["Fn::GetAtt"][0]).toMatch(/^Media/);
    return (suffix as string).replace(/^\//, "");
  };
  const granted = (handler: string) => {
    const s3 = roleStatements(handler).filter((s) => list(s.Action).some((a) => a.startsWith("s3:")));
    const objects = (action: string) =>
      s3.filter((s) => list(s.Action).includes(action)).flatMap((s) => list(s.Resource).map(keyOf)).sort();
    const listing = s3.filter((s) => list(s.Action).includes("s3:ListBucket"));
    for (const statement of listing) {
      expect(statement.Resource["Fn::GetAtt"][0], handler).toMatch(/^Media/);
    }
    return {
      actions: [...new Set(s3.flatMap((s) => list(s.Action)))].sort(),
      get: objects("s3:GetObject"),
      put: objects("s3:PutObject"),
      list: listing.flatMap((s) => list(s.Condition!.StringLike["s3:prefix"] as string | string[])).sort(),
    };
  };

  it("covers every function of the stack", () => {
    expect(Object.keys(functions).sort()).toEqual(Object.keys(GRANTS).sort());
  });

  it.each(Object.entries(GRANTS))("%s reads, writes and lists only its own keys", (handler, expected) => {
    const actual = granted(handler);
    expect(actual.get, "reads").toEqual([...expected.get].sort());
    expect(actual.put, "writes").toEqual([...expected.put].sort());
    expect(actual.list, "lists").toEqual([...expected.list].sort());
    expect(actual.actions.every((a) => ["s3:GetObject", "s3:PutObject", "s3:ListBucket"].includes(a))).toBe(true);
  });

  it.each(Object.keys(GRANTS))("the boundary allows every action %s holds", (handler) => {
    const allowed = boundary.filter((s) => s.Effect === "Allow").flatMap((s) => list(s.Action));
    for (const action of roleStatements(handler).flatMap((s) => list(s.Action))) {
      const service = action.split(":")[0];
      expect(allowed.includes(action) || allowed.includes(`${service}:*`), action).toBe(true);
    }
  });
});
