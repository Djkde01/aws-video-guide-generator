import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import {
  App,
  CfnOutput,
  CliCredentialsStackSynthesizer,
  Duration,
  RemovalPolicy,
  Size,
  Stack,
  Tags,
} from "aws-cdk-lib";
import { Platform } from "aws-cdk-lib/aws-ecr-assets";
import { Architecture, DockerImageCode, DockerImageFunction } from "aws-cdk-lib/aws-lambda";
import { LogGroup, RetentionDays } from "aws-cdk-lib/aws-logs";
import { BlockPublicAccess, Bucket } from "aws-cdk-lib/aws-s3";
import { REGION } from "../lib/video-guide-stack.js";

// Temporary stack for the render spike. It is destroyed once the gate passes.
const app = new App({ analyticsReporting: false });
export const stack = new Stack(app, "VideoGuideRenderSpike", {
  env: { region: REGION },
  // Deploy as the operator, so the identity policy in iam/ is the real limit.
  synthesizer: new CliCredentialsStackSynthesizer(),
});
Tags.of(stack).add("project", "video-guide");

const bucket = new Bucket(stack, "Clips", {
  blockPublicAccess: BlockPublicAccess.BLOCK_ALL,
  enforceSSL: true,
  removalPolicy: RemovalPolicy.DESTROY,
  autoDeleteObjects: true,
  lifecycleRules: [{ expiration: Duration.days(1) }],
});

const render = new DockerImageFunction(stack, "Render", {
  code: DockerImageCode.fromImageAsset(
    join(dirname(fileURLToPath(import.meta.url)), "..", "..", "pipeline"),
    { platform: Platform.LINUX_AMD64 },
  ),
  architecture: Architecture.X86_64,
  memorySize: 3008,
  ephemeralStorageSize: Size.mebibytes(2048),
  timeout: Duration.minutes(15),
  logGroup: new LogGroup(stack, "RenderLogs", {
    retention: RetentionDays.ONE_WEEK,
    removalPolicy: RemovalPolicy.DESTROY,
  }),
  environment: { BUCKET: bucket.bucketName },
});
bucket.grantPut(render);

new CfnOutput(stack, "FunctionName", { value: render.functionName });
new CfnOutput(stack, "BucketName", { value: bucket.bucketName });
