// CloudFormation templates are untyped JSON, so these tests read them loosely.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { App } from "aws-cdk-lib";
import { describe, expect, it, onTestFinished } from "vitest";
import { REGION, VideoGuideStack } from "../lib/video-guide-stack.js";
import { definition, functionsByHandler, synthesize, tasks } from "./helpers.js";

const template = synthesize();
const render = functionsByHandler(template)["video/lambda/render.handler"];

function roleStatements(fn: Record<string, any>) {
  const role = fn.Role["Fn::GetAtt"][0];
  return Object.values(template.findResources("AWS::IAM::Policy"))
    .filter((policy) => policy.Properties.Roles.some((ref: { Ref: string }) => ref.Ref === role))
    .flatMap((policy) => policy.Properties.PolicyDocument.Statement as Record<string, any>[]);
}

describe("AC-render-lambda-synth", () => {
  it("renders on a Node container Lambda with room for Chrome", () => {
    expect(render, "Render function").toBeDefined();
    expect(render.PackageType).toBe("Image");
    expect(render.MemorySize).toBe(3008);
    expect(render.Timeout).toBe(900);
    expect(render.Architectures).toEqual(["x86_64"]);
    expect(render.EphemeralStorage.Size).toBeGreaterThanOrEqual(4096);
  });

  it("builds the image from the video package, with Chrome Headless Shell and the bundle", () => {
    const outdir = mkdtempSync(join(tmpdir(), "render-synth-"));
    onTestFinished(() => rmSync(outdir, { recursive: true, force: true }));
    const app = new App({ outdir });
    new VideoGuideStack(app, "Test", { env: { region: REGION } });
    const assembly = app.synth();
    const manifest = JSON.parse(
      readFileSync(join(assembly.directory, "Test.assets.json"), "utf8"),
    ) as { dockerImages: Record<string, { source: { directory: string; dockerFile?: string; platform?: string } }> };
    const image = Object.values(manifest.dockerImages).find((asset) => asset.source.dockerFile === "video/Dockerfile");
    expect(image, "video image asset").toBeDefined();
    expect(image!.source.platform).toBe("linux/amd64");
    const staged = join(assembly.directory, image!.source.directory);
    for (const file of ["video/Dockerfile", "video/lambda/render.mjs", "video/src/index.ts", "pnpm-lock.yaml"]) {
      expect(existsSync(join(staged, file)), file).toBe(true);
    }
    for (const file of ["node_modules", "video/node_modules", "video/tests", "pipeline", "infra/lib", "web/src", ".dwp", "tmp"]) {
      expect(existsSync(join(staged, file)), file).toBe(false);
    }
    const dockerfile = readFileSync(join(staged, "video/Dockerfile"), "utf8");
    expect(dockerfile).toMatch(/^FROM public\.ecr\.aws\/lambda\/nodejs:24/m);
    expect(dockerfile).toContain("lambda/build.mjs");
  });

  it("keeps the Render role inside the permissions boundary", () => {
    // The boundary comes from cdk.json, as cdk synth and cdk deploy read it.
    const { context } = JSON.parse(readFileSync(new URL("../cdk.json", import.meta.url), "utf8"));
    const bounded = synthesize(context);
    const fn = functionsByHandler(bounded)["video/lambda/render.handler"];
    const role = bounded.toJSON().Resources[fn.Role["Fn::GetAtt"][0]];
    expect(JSON.stringify(role.Properties.PermissionsBoundary)).toContain("video-guide-boundary");
  });

  it("reads only the render props and writes only its chunk and its cost", () => {
    const statements = roleStatements(render).map((statement) => ({
      actions: ([] as string[]).concat(statement.Action),
      resource: JSON.stringify(statement.Resource),
      condition: statement.Condition,
    }));
    const objects = statements.filter((statement) => statement.actions.some((a) => a.endsWith("Object")));
    expect(objects.map((s) => s.actions.join())).toEqual(["s3:GetObject", "s3:PutObject", "s3:PutObject"]);
    expect(objects[0].resource).toContain('"/videos/*/render-props.json"');
    expect(objects[1].resource).toContain('"/videos/*/chunks/*"');
    expect(objects[2].resource).toContain("/costs/*");
    const listing = statements.filter((statement) => statement.actions.includes("s3:ListBucket"));
    expect(listing).toHaveLength(1);
    expect(listing[0].condition).toEqual({ StringLike: { "s3:prefix": ["costs/*"] } });
    const rest = statements.filter(
      (statement) => !statement.actions.some((a) => a.startsWith("s3:") || a.startsWith("logs:")),
    );
    expect(rest).toEqual([]);
  });

  it("gives the render the spend limit, the bucket and its Chrome tabs", () => {
    expect(Object.keys(render.Environment.Variables).sort()).toEqual(["BUCKET", "RENDER_CONCURRENCY", "SPEND_LIMIT_USD"]);
    expect(render.Environment.Variables.RENDER_CONCURRENCY).toBe("2");
  });

  it("renders the chunks the step that plans the render props cuts", () => {
    const states = definition(template).States;
    const steps = states.Videos.ItemProcessor.States;
    expect(steps.RenderProps.Next).toBe("Chunks");
    expect(steps.Chunks.ItemProcessor.StartAt).toBe("Render");
    expect(tasks(states).map(([name]) => name)).toContain("Render");
    expect(functionsByHandler(template)["video_guide.handlers.steps.render_props"]).toBeDefined();
  });
});
