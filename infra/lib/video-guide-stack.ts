import { Stack, type StackProps } from "aws-cdk-lib";
import type { Construct } from "constructs";

export const REGION = "us-west-2";

export class VideoGuideStack extends Stack {
  constructor(scope: Construct, id: string, props: StackProps) {
    super(scope, id, props);
  }
}
