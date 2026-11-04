import { App } from "aws-cdk-lib";
import { REGION, VideoGuideStack } from "../lib/video-guide-stack.js";

const app = new App({ analyticsReporting: false });
new VideoGuideStack(app, "VideoGuide", { env: { region: REGION } });
