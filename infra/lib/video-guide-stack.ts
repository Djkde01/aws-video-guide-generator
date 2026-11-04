import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { CfnOutput, CfnParameter, Duration, RemovalPolicy, Size, Stack, type StackProps } from "aws-cdk-lib";
import { CfnBudget } from "aws-cdk-lib/aws-budgets";
import { Platform } from "aws-cdk-lib/aws-ecr-assets";
import { PolicyStatement } from "aws-cdk-lib/aws-iam";
import { Architecture, DockerImageCode, DockerImageFunction } from "aws-cdk-lib/aws-lambda";
import { LogGroup, RetentionDays } from "aws-cdk-lib/aws-logs";
import { BlockPublicAccess, Bucket } from "aws-cdk-lib/aws-s3";
import {
  Chain,
  DefinitionBody,
  Errors,
  JitterType,
  JsonPath,
  Map as MapState,
  StateMachine,
  StateMachineType,
  type TaskStateBase,
} from "aws-cdk-lib/aws-stepfunctions";
import { LambdaInvoke } from "aws-cdk-lib/aws-stepfunctions-tasks";
import type { Construct } from "constructs";

export const REGION = "us-west-2";

const SCRIPT_MODEL = "mistral.mistral-large-3-675b-instruct";
const IMAGE_MODEL = "stability.stable-image-core-v1:1";
const BUDGET_USD = 50;
// The code stops 1 USD early, which covers what the spikes spent before these records existed.
const DEFAULT_SPEND_LIMIT_USD = "49";
const LIMITS = {
  default: { MAX_VIDEOS: "5", MIN_MINUTES: "3", MAX_MINUTES: "10" },
  demo: { MAX_VIDEOS: "1", MIN_MINUTES: "3", MAX_MINUTES: "4" },
};
const MAX_CONCURRENT_VIDEOS = 5;
// A retry cannot help these: the document stays the same, and so does the spend.
const FINAL_ERRORS = ["SpendLimitExceeded", "DocumentRejected"];

interface Step {
  name: string;
  handler: string;
  timeout: Duration;
  memorySize?: number;
  environment?: Record<string, string>;
  reads?: string[];
  writes?: string[];
  spends?: boolean;
  readsSpend?: boolean;
  models?: string[];
  speaks?: boolean;
}

export class VideoGuideStack extends Stack {
  constructor(scope: Construct, id: string, props: StackProps) {
    super(scope, id, props);

    const limitsName = (this.node.tryGetContext("limits") ?? "default") as string;
    if (!(limitsName in LIMITS)) {
      throw new Error(`Unknown limits "${limitsName}". Use one of: ${Object.keys(LIMITS).join(", ")}`);
    }
    const limits = LIMITS[limitsName as keyof typeof LIMITS];
    // Spend records go with the bucket, so a redeploy after a destroy sets what is left.
    const spendLimitUsd = String(this.node.tryGetContext("spendLimitUsd") ?? DEFAULT_SPEND_LIMIT_USD);
    const spendLimit = spendLimitUsd.trim() === "" ? Number.NaN : Number(spendLimitUsd);
    if (!(spendLimit >= 0 && spendLimit <= BUDGET_USD)) {
      throw new Error(`spendLimitUsd must be from 0 to ${BUDGET_USD}, got "${spendLimitUsd}"`);
    }

    const bucket = new Bucket(this, "Media", {
      blockPublicAccess: BlockPublicAccess.BLOCK_ALL,
      enforceSSL: true,
      // A destroy fails until the bucket is emptied by hand, so videos and spend records are
      // never lost by accident. CDK's automatic emptying would add a role with wildcard actions.
      removalPolicy: RemovalPolicy.DESTROY,
    });

    const pipelineDirectory = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "pipeline");

    const task = (step: Step): TaskStateBase => {
      const fn = new DockerImageFunction(this, step.name, {
        code: DockerImageCode.fromImageAsset(pipelineDirectory, {
          platform: Platform.LINUX_AMD64,
          cmd: [`video_guide.handlers.steps.${step.handler}`],
        }),
        architecture: Architecture.X86_64,
        memorySize: step.memorySize ?? 512,
        ephemeralStorageSize: Size.gibibytes(step.handler === "render" ? 4 : 1),
        timeout: step.timeout,
        logGroup: new LogGroup(this, `${step.name}Logs`, {
          retention: RetentionDays.ONE_WEEK,
          removalPolicy: RemovalPolicy.DESTROY,
        }),
        environment: {
          BUCKET: bucket.bucketName,
          ...(step.spends ? { SPEND_LIMIT_USD: spendLimitUsd } : {}),
          ...step.environment,
        },
      });
      return this.workflowTask(step, fn, bucket);
    };

    const extract = task({
      name: "Extract",
      handler: "extract",
      timeout: Duration.minutes(2),
      memorySize: 1024,
      reads: ["uploads"],
      writes: ["documents"],
    });
    const plan = task({
      name: "Plan",
      handler: "plan",
      timeout: Duration.minutes(6),
      environment: limits,
      reads: ["documents"],
      spends: true,
      models: [SCRIPT_MODEL],
    });
    const script = task({
      name: "Script",
      handler: "script",
      timeout: Duration.minutes(11),
      reads: ["documents"],
      writes: ["videos"],
      spends: true,
      models: [SCRIPT_MODEL],
    });
    const illustrate = task({
      name: "Illustrate",
      handler: "illustrate",
      // Up to 3 cycles, with one reworded retry each, at the client's 2-minute read timeout.
      timeout: Duration.minutes(13),
      reads: ["videos"],
      writes: ["videos"],
      spends: true,
      models: [IMAGE_MODEL],
    });
    const maps = task({
      name: "Maps",
      handler: "maps",
      timeout: Duration.minutes(2),
      memorySize: 1024,
      reads: ["videos"],
      writes: ["videos"],
    });
    const narrate = task({
      name: "Narrate",
      handler: "narrate",
      timeout: Duration.minutes(10),
      reads: ["videos"],
      writes: ["videos"],
      spends: true,
      speaks: true,
    });
    const render = task({
      name: "Render",
      handler: "render",
      timeout: Duration.minutes(15),
      memorySize: 3008,
      reads: ["videos"],
      writes: ["videos"],
    });
    const storeMetadata = task({
      name: "StoreMetadata",
      handler: "store_metadata",
      timeout: Duration.minutes(1),
      reads: ["videos"],
      writes: ["videos"],
      readsSpend: true,
    });

    const videos = new MapState(this, "Videos", {
      itemsPath: "$.videos",
      maxConcurrency: MAX_CONCURRENT_VIDEOS,
      itemSelector: {
        "document_key.$": "$.document_key",
        "document_id.$": "$.document_id",
        "text_key.$": "$.text_key",
        video: JsonPath.stringAt("$$.Map.Item.Value"),
      },
    }).itemProcessor(
      Chain.start(script).next(illustrate).next(maps).next(narrate).next(render).next(storeMetadata),
    );

    const workflow = new StateMachine(this, "Workflow", {
      stateMachineName: "VideoGuide-Workflow",
      stateMachineType: StateMachineType.STANDARD,
      timeout: Duration.hours(2),
      definitionBody: DefinitionBody.fromChainable(Chain.start(extract).next(plan).next(videos)),
    });

    const alertEmail = new CfnParameter(this, "AlertEmail", {
      type: "String",
      description: "Address that receives the spend alerts",
    });
    new CfnBudget(this, "Budget", {
      budget: {
        budgetName: "VideoGuide-Spend",
        budgetType: "COST",
        timeUnit: "MONTHLY",
        budgetLimit: { amount: BUDGET_USD, unit: "USD" },
        // The default nets out credits, so an alert would never fire while they last.
        costTypes: { includeCredit: false },
      },
      notificationsWithSubscribers: [50, 80].map((threshold) => ({
        notification: {
          comparisonOperator: "GREATER_THAN",
          notificationType: "ACTUAL",
          threshold,
          thresholdType: "PERCENTAGE",
        },
        subscribers: [{ subscriptionType: "EMAIL", address: alertEmail.valueAsString }],
      })),
    });

    new CfnOutput(this, "BucketName", { value: bucket.bucketName });
    new CfnOutput(this, "WorkflowArn", { value: workflow.stateMachineArn });
  }

  private workflowTask(step: Step, fn: DockerImageFunction, bucket: Bucket): TaskStateBase {
    for (const prefix of step.reads ?? []) {
      fn.addToRolePolicy(
        new PolicyStatement({ actions: ["s3:GetObject"], resources: [bucket.arnForObjects(`${prefix}/*`)] }),
      );
    }
    for (const prefix of [...(step.writes ?? []), ...(step.spends ? ["costs"] : [])]) {
      fn.addToRolePolicy(
        new PolicyStatement({ actions: ["s3:PutObject"], resources: [bucket.arnForObjects(`${prefix}/*`)] }),
      );
    }
    if (step.spends || step.readsSpend) {
      fn.addToRolePolicy(
        new PolicyStatement({
          actions: ["s3:ListBucket"],
          resources: [bucket.bucketArn],
          conditions: { StringLike: { "s3:prefix": ["costs/*"] } },
        }),
      );
    }
    if (step.models) {
      fn.addToRolePolicy(
        new PolicyStatement({
          actions: ["bedrock:InvokeModel"],
          resources: step.models.map((model) => `arn:aws:bedrock:${REGION}::foundation-model/${model}`),
        }),
      );
    }
    if (step.speaks) {
      // Polly has no resource to name for this action.
      fn.addToRolePolicy(new PolicyStatement({ actions: ["polly:SynthesizeSpeech"], resources: ["*"] }));
    }

    const invoke = new LambdaInvoke(this, `${step.name}Task`, {
      stateName: step.name,
      lambdaFunction: fn,
      payloadResponseOnly: true,
      retryOnServiceExceptions: false,
    });
    invoke.addRetry({ errors: FINAL_ERRORS, maxAttempts: 0 });
    // A per-minute quota needs longer than the general backoff to recover.
    invoke.addRetry({
      errors: ["ThrottlingException"],
      maxAttempts: 4,
      interval: Duration.seconds(30),
      backoffRate: 2,
      jitterStrategy: JitterType.FULL,
    });
    invoke.addRetry({
      errors: [Errors.ALL],
      maxAttempts: 3,
      interval: Duration.seconds(5),
      backoffRate: 2,
    });
    return invoke;
  }
}
