import { App, CliCredentialsStackSynthesizer } from "aws-cdk-lib";
import { REGION, VideoGuideStack } from "../lib/video-guide-stack.js";

const app = new App({ analyticsReporting: false });
export const stack = new VideoGuideStack(app, "VideoGuide", {
  env: { region: REGION },
  // Deploy as the operator, so the identity policy in iam/ is the real limit.
  synthesizer: new CliCredentialsStackSynthesizer(),
});
