// Asset manifests are untyped JSON, so this test reads them loosely.
/* eslint-disable @typescript-eslint/no-explicit-any */
import * as fs from "node:fs";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { App } from "aws-cdk-lib";
import { describe, expect, it, onTestFinished, vi } from "vitest";
import { REGION, VideoGuideStack } from "../lib/video-guide-stack.js";
import { functionsByHandler, synthesize } from "./helpers.js";

const catalogDirectory = fileURLToPath(new URL("../../video/src", import.meta.url));

// What the stack reads as the catalog, so a test can stand in for an edit of settings.json.
const edited = vi.hoisted(() => ({ catalog: undefined as string | undefined }));
vi.mock("node:fs", async (original) => {
  const real = await original<typeof fs>();
  const readFileSync = ((path: fs.PathOrFileDescriptor, ...rest: any[]) =>
    edited.catalog !== undefined && String(path).endsWith("settings.json")
      ? edited.catalog
      : (real.readFileSync as any)(path, ...rest)) as typeof fs.readFileSync;
  return { ...real, readFileSync, default: { ...real, readFileSync } };
});

const pipelineImage = () =>
  JSON.stringify(functionsByHandler(synthesize())["video_guide.handlers.steps.plan"].Code.ImageUri);

describe("the pipeline image", () => {
  it("builds with video/src as the build context named catalog, as its Dockerfile copies it", () => {
    const outdir = mkdtempSync(join(tmpdir(), "pipeline-synth-"));
    onTestFinished(() => rmSync(outdir, { recursive: true, force: true }));
    const app = new App({ outdir });
    new VideoGuideStack(app, "Test", { env: { region: REGION } });
    const assembly = app.synth();
    const manifest = JSON.parse(readFileSync(join(assembly.directory, "Test.assets.json"), "utf8"));
    const images = Object.values(manifest.dockerImages) as { source: Record<string, any> }[];
    const pipeline = images.filter((asset) => asset.source.dockerFile !== "video/Dockerfile");
    expect(pipeline).toHaveLength(1);
    expect(pipeline[0].source.dockerBuildContexts).toEqual({ catalog: catalogDirectory });
    const dockerfile = readFileSync(join(assembly.directory, pipeline[0].source.directory, "Dockerfile"), "utf8");
    expect(dockerfile).toContain("COPY --from=catalog settings.json /video/src/settings.json");
  });

  it("rebuilds when the catalog's contents change, which CDK does not see from its path", () => {
    const before = pipelineImage();
    expect(pipelineImage()).toBe(before);

    edited.catalog = readFileSync(join(catalogDirectory, "settings.json"), "utf8").replace("generic", "office");
    onTestFinished(() => {
      edited.catalog = undefined;
    });

    expect(pipelineImage()).not.toBe(before);
  });
});
