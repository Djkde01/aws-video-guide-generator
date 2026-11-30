import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { ArnFormat, CfnOutput, CfnParameter, Duration, RemovalPolicy, Size, Stack, type StackProps } from "aws-cdk-lib";
import { CfnBudget } from "aws-cdk-lib/aws-budgets";
import { Distribution, ViewerProtocolPolicy } from "aws-cdk-lib/aws-cloudfront";
import { S3BucketOrigin } from "aws-cdk-lib/aws-cloudfront-origins";
import { Platform } from "aws-cdk-lib/aws-ecr-assets";
import { PolicyStatement } from "aws-cdk-lib/aws-iam";
import {
  Architecture,
  DockerImageCode,
  DockerImageFunction,
  FunctionUrlAuthType,
  HttpMethod,
} from "aws-cdk-lib/aws-lambda";
import { LogGroup, RetentionDays } from "aws-cdk-lib/aws-logs";
import { BlockPublicAccess, Bucket, HttpMethods } from "aws-cdk-lib/aws-s3";
import { Secret } from "aws-cdk-lib/aws-secretsmanager";
import {
  Chain,
  Choice,
  Condition,
  DefinitionBody,
  Errors,
  Fail,
  JitterType,
  JsonPath,
  Map as MapState,
  Parallel,
  StateMachine,
  StateMachineType,
  TaskInput,
  type TaskStateBase,
} from "aws-cdk-lib/aws-stepfunctions";
import { LambdaInvoke } from "aws-cdk-lib/aws-stepfunctions-tasks";
import type { Construct } from "constructs";

export const REGION = "us-west-2";

const SCRIPT_MODEL = "mistral.mistral-large-3-675b-instruct";
const BUDGET_USD = 50;
// The code stops 1 USD early, which covers what the spikes spent before these records existed.
const DEFAULT_SPEND_LIMIT_USD = "49";
const LIMITS = {
  default: { MAX_VIDEOS: "5", MIN_MINUTES: "3", MAX_MINUTES: "10" },
  demo: { MAX_VIDEOS: "1", MIN_MINUTES: "3", MAX_MINUTES: "4" },
};
// Polly's 8 calls a second over Narrate's 4 zones at once per video, and the render Lambdas
// at once (videos times chunks) under a new account's Lambda concurrency: docs/PERFORMANCE.md.
const MAX_CONCURRENT_VIDEOS = 2;
const MAX_CONCURRENT_CHUNKS = 4;
const WORKFLOW_NAME = "VideoGuide-Workflow";
const DAILY_GENERATION_CAP = "5";
// A retry cannot help these: the document stays the same, and so does the spend. StageError is a
// stage refusing its input before spending; ChunkMissing is Concat finding a chunk not stored.
// Lambda reports a Python exception by its class name and a Node one by its error.name.
// ScriptRejected is left out on purpose: each attempt writes a new script, and one usually passes.
const FINAL_ERRORS = ["SpendLimitExceeded", "DocumentRejected", "StageError", "ChunkMissing"];
// The message extract.FORMATS gives, as the cause the API shows for a DocumentRejected failure.
const UNSUPPORTED_CAUSE = JSON.stringify({ errorMessage: "Upload a PDF, TXT or MD file." });
// Step Functions reports a Lambda that runs past its own timeout as this error
// (https://docs.aws.amazon.com/step-functions/latest/dg/concepts-error-handling.html, "Error names").
const LAMBDA_TIMEOUT = "Sandbox.Timedout";
// video/lambda/guarded.mjs cancels a video step before that timeout, to record its cost, and fails
// it under this name: a retry reaches the same deadline, and pays again.
const DEADLINE_REACHED = "DeadlineReached";

interface Step {
  name: string;
  handler: string;
  // A handler of video/lambda/, on the Render image, instead of the pipeline's.
  video?: boolean;
  timeout: Duration;
  memorySize?: number;
  storageGiB?: number;
  environment?: Record<string, string>;
  // Each a prefix, or an exact key pattern when it holds a wildcard of its own.
  reads?: string[];
  writes?: string[];
  // Key patterns the step lists, besides the spend records a step that spends lists.
  lists?: string[];
  spends?: boolean;
  // What the task passes its Lambda, when not its whole input.
  input?: TaskInput;
  // A second attempt on the same input times out again, and pays again.
  timeoutIsFinal?: boolean;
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
      // Browsers post uploads straight here. Each post still needs a policy signed by the API.
      cors: [{ allowedMethods: [HttpMethods.POST], allowedOrigins: ["*"], allowedHeaders: ["*"] }],
      // A destroy fails until the bucket is emptied by hand, so videos and spend records are
      // never lost by accident. CDK's automatic emptying would add a role with wildcard actions.
      removalPolicy: RemovalPolicy.DESTROY,
    });

    const repositoryDirectory = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
    const pipelineDirectory = join(repositoryDirectory, "pipeline");

    // The pipeline reads the catalog of settings video/ draws from (video/src/settings.json), outside
    // its directory, so the image gets video/src as a second build context. CDK hashes a build
    // context by its path alone, so the catalog's contents go into the hash: an edit rebuilds it.
    const catalogDirectory = join(repositoryDirectory, "video", "src");
    const catalogHash = createHash("sha256")
      .update(readFileSync(join(catalogDirectory, "settings.json"), "utf8"))
      .digest("hex");
    const image = (handler: string) =>
      DockerImageCode.fromImageAsset(pipelineDirectory, {
        platform: Platform.LINUX_AMD64,
        cmd: [handler],
        buildContexts: { catalog: catalogDirectory },
        extraHash: catalogHash,
      });
    // Remotion draws the props in Node, with Chrome Headless Shell. The image builds from the
    // repository root, narrowed by .dockerignore, because the lockfile lives there.
    const videoImage = (handler: string) =>
      DockerImageCode.fromImageAsset(repositoryDirectory, {
        file: "video/Dockerfile",
        platform: Platform.LINUX_AMD64,
        cmd: [handler],
      });

    const task = (step: Step): TaskStateBase => {
      const fn = new DockerImageFunction(this, step.name, {
        code: step.video
          ? videoImage(`video/lambda/${step.handler}.handler`)
          : image(`video_guide.handlers.steps.${step.handler}`),
        architecture: Architecture.X86_64,
        memorySize: step.memorySize ?? 512,
        ephemeralStorageSize: Size.gibibytes(step.storageGiB ?? 1),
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

    // Ingest: one branch per extension, each ending in Sanitize. An upload is uploads/<id>/<file>.
    const ingestStep = (name: string, handler: string, memorySize?: number): Step => ({
      name,
      handler,
      timeout: Duration.minutes(2),
      memorySize,
      reads: ["uploads"],
      writes: ["documents/*/raw.txt"],
    });
    const ingestText = task(ingestStep("IngestText", "ingest_text"));
    const ingestPdf = task(ingestStep("IngestPdf", "ingest_pdf", 1024));
    // Rejects every Word file before reading it, so it needs no access to the bucket.
    const ingestDocx = task({ name: "IngestDocx", handler: "ingest_docx", timeout: Duration.seconds(30) });
    const sanitize = task({
      name: "Sanitize",
      handler: "sanitize",
      timeout: Duration.minutes(1),
      reads: ["documents/*/raw.txt"],
      writes: ["documents/*/text.txt", "documents/*/meta/ingest.json"],
    });
    const plan = task({
      name: "Plan",
      handler: "plan",
      timeout: Duration.minutes(15),
      environment: limits,
      reads: ["documents/*/text.txt"],
      writes: ["documents/*/plan.json", "documents/*/meta/plan.json"],
      spends: true,
      models: [SCRIPT_MODEL],
    });
    const script = task({
      name: "Script",
      handler: "script",
      timeout: Duration.minutes(15),
      reads: ["documents/*/text.txt", "documents/*/plan.json"],
      writes: ["videos/*/script.json", "videos/*/meta/script.json"],
      spends: true,
      models: [SCRIPT_MODEL],
    });
    // The Map layout stage, still named after its handler.
    const maps = task({
      name: "Maps",
      handler: "maps",
      timeout: Duration.minutes(2),
      memorySize: 1024,
      reads: ["videos/*/script.json"],
      writes: ["videos/*/layout.json", "videos/*/meta/layout.json"],
    });
    const narrate = task({
      name: "Narrate",
      handler: "narrate",
      timeout: Duration.minutes(10),
      reads: ["videos/*/script.json"],
      writes: ["videos/*/audio", "videos/*/timing.json", "videos/*/meta/narrate.json"],
      spends: true,
      speaks: true,
    });
    // The Assemble stage, still named after its handler.
    const renderProps = task({
      name: "RenderProps",
      handler: "render_props",
      timeout: Duration.minutes(1),
      reads: ["videos/*/script.json", "videos/*/timing.json", "videos/*/layout.json"],
      writes: ["videos/*/render-props.json", "videos/*/meta/assemble.json"],
    });
    const render = task({
      name: "Render",
      handler: "render",
      video: true,
      timeout: Duration.minutes(15),
      // The account caps Lambda at 3008 MB (about 2 vCPUs) until a quota increase; 10240 gives 6.
      memorySize: 3008,
      storageGiB: 4,
      // Remotion's default, half the vCPUs, is one tab here; the first real render took 14 minutes with it.
      environment: { RENDER_CONCURRENCY: "2" },
      reads: ["videos/*/render-props.json"],
      writes: ["videos/*/chunks"],
      spends: true,
      timeoutIsFinal: true,
    });
    const concat = task({
      name: "Concat",
      handler: "concat",
      video: true,
      timeout: Duration.minutes(5),
      memorySize: 1024,
      storageGiB: 2,
      reads: ["videos/*/render-props.json", "videos/*/chunks", "videos/*/audio"],
      writes: ["videos/*/video.mp4", "videos/*/meta/concat.json"],
      // It lists the video's own chunks; IAM cannot name that video, so any video's chunks.
      lists: ["videos/*/chunks/*"],
      spends: true,
      input: TaskInput.fromObject({
        video_id: JsonPath.stringAt("$.video_id"),
        render_props_key: JsonPath.stringAt("$.render_props_key"),
        chunks: JsonPath.listAt("$.chunks"),
      }),
    });

    const unsupported = new Fail(this, "UnsupportedDocument", {
      error: "DocumentRejected",
      cause: UNSUPPORTED_CAUSE,
    });
    // JSONPath string matching is case-sensitive, and ingest reads NOTES.MD as Markdown, so this one
    // state compares in JSONata, on the lowercased key. With no Output it passes its input on.
    const extensionIs = (...extensions: string[]) =>
      Condition.jsonata(
        `{% ${extensions
          .map((extension) => `$substring($lowercase($states.input.document_key), -${extension.length}) = '${extension}'`)
          .join(" or ")} %}`,
      );
    const ingest = Choice.jsonata(this, "Ingest")
      .when(extensionIs(".txt", ".md"), ingestText)
      .when(extensionIs(".pdf"), ingestPdf)
      .when(extensionIs(".docx"), ingestDocx)
      .otherwise(unsupported);
    for (const branch of [ingestText, ingestPdf, ingestDocx]) branch.next(sanitize);

    // Both read only the script, so they run at once; Assemble reads one object of their keys.
    const narrateAndMaps = new Parallel(this, "NarrateAndMaps", {
      resultSelector: {
        "video_id.$": "$[0].video_id",
        "script_key.$": "$[0].script_key",
        "timing_key.$": "$[0].timing_key",
        "audio_prefix.$": "$[0].audio_prefix",
        "layout_key.$": "$[1].layout_key",
      },
    })
      .branch(narrate)
      .branch(maps);
    // Each render returns its chunk's key, which Concat derives again, so none of it is kept.
    const chunks = new MapState(this, "Chunks", {
      itemsPath: "$.chunks",
      maxConcurrency: MAX_CONCURRENT_CHUNKS,
      itemSelector: {
        "video_id.$": "$.video_id",
        "render_props_key.$": "$.render_props_key",
        chunk: JsonPath.stringAt("$$.Map.Item.Value"),
      },
      resultPath: JsonPath.DISCARD,
    }).itemProcessor(render);

    const videos = new MapState(this, "Videos", {
      itemsPath: "$.video_ids",
      maxConcurrency: MAX_CONCURRENT_VIDEOS,
      itemSelector: {
        "document_key.$": "$.document_key",
        "document_id.$": "$.document_id",
        "text_key.$": "$.text_key",
        "plan_key.$": "$.plan_key",
        video_id: JsonPath.stringAt("$$.Map.Item.Value"),
      },
      // Each video's record is its fragments in S3, so the output stays the plan's ids.
      resultPath: JsonPath.DISCARD,
    }).itemProcessor(Chain.start(script).next(narrateAndMaps).next(renderProps).next(chunks).next(concat));
    sanitize.next(plan).next(videos);

    const workflow = new StateMachine(this, "Workflow", {
      stateMachineName: WORKFLOW_NAME,
      stateMachineType: StateMachineType.STANDARD,
      timeout: Duration.hours(2),
      definitionBody: DefinitionBody.fromChainable(ingest),
    });

    const accessCode = new Secret(this, "AccessCode", {
      secretName: "VideoGuide-AccessCode",
      // Generated here so that no value reaches the template, and short enough to type on stage.
      generateSecretString: { passwordLength: 24, excludePunctuation: true },
    });
    const api = new DockerImageFunction(this, "Api", {
      code: image("video_guide.api.handler"),
      architecture: Architecture.X86_64,
      memorySize: 256,
      timeout: Duration.seconds(15),
      logGroup: new LogGroup(this, "ApiLogs", {
        retention: RetentionDays.ONE_WEEK,
        removalPolicy: RemovalPolicy.DESTROY,
      }),
      environment: {
        BUCKET: bucket.bucketName,
        WORKFLOW_ARN: workflow.stateMachineArn,
        ACCESS_CODE_SECRET: accessCode.secretArn,
        DAILY_GENERATION_CAP,
      },
    });
    const apiUrl = api.addFunctionUrl({
      authType: FunctionUrlAuthType.NONE,
      cors: {
        allowedOrigins: ["*"],
        allowedMethods: [HttpMethod.GET, HttpMethod.POST],
        allowedHeaders: ["content-type", "x-access-code"],
      },
    });
    const allowApi = (actions: string[], resources: string[], conditions?: Record<string, unknown>) =>
      api.addToRolePolicy(new PolicyStatement({ actions, resources, conditions }));
    // Signed URLs act with these permissions, so they limit what a URL can ever reach.
    allowApi(["s3:PutObject"], [bucket.arnForObjects("uploads/*")]);
    // A video's record is merged from its stages' fragments, or read from its legacy metadata.json.
    allowApi(
      ["s3:GetObject"],
      [
        bucket.arnForObjects("videos/*/metadata.json"),
        bucket.arnForObjects("videos/*/video.mp4"),
        bucket.arnForObjects("videos/*/meta/*.json"),
        bucket.arnForObjects("documents/*/meta/*.json"),
      ],
    );
    // costs/ is listed to add a video's spend up; the records hold their amount in the key. A
    // document's fragments are listed to tell how far its generation is.
    allowApi(["s3:ListBucket"], [bucket.bucketArn], {
      StringLike: { "s3:prefix": ["uploads/*", "videos/*", "costs/*", "documents/*/meta/*"] },
    });
    allowApi(["states:StartExecution", "states:ListExecutions"], [workflow.stateMachineArn]);
    allowApi(
      ["states:DescribeExecution", "states:GetExecutionHistory"],
      [
        this.formatArn({
          service: "states",
          resource: "execution",
          resourceName: `${WORKFLOW_NAME}:*`,
          arnFormat: ArnFormat.COLON_RESOURCE_NAME,
        }),
      ],
    );
    allowApi(["secretsmanager:GetSecretValue"], [accessCode.secretArn]);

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

    // The web app, served only through CloudFront. Its files are uploaded after the deploy,
    // because the build needs the API address this stack creates.
    const site = new Bucket(this, "Site", {
      blockPublicAccess: BlockPublicAccess.BLOCK_ALL,
      enforceSSL: true,
      removalPolicy: RemovalPolicy.DESTROY,
    });
    const distribution = new Distribution(this, "SiteDistribution", {
      defaultBehavior: {
        origin: S3BucketOrigin.withOriginAccessControl(site),
        viewerProtocolPolicy: ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
      },
      defaultRootObject: "index.html",
    });

    new CfnOutput(this, "SiteUrl", { value: `https://${distribution.distributionDomainName}` });
    new CfnOutput(this, "SiteBucket", { value: site.bucketName });
    new CfnOutput(this, "SiteDistributionId", { value: distribution.distributionId });
    new CfnOutput(this, "BucketName", { value: bucket.bucketName });
    new CfnOutput(this, "WorkflowArn", { value: workflow.stateMachineArn });
    new CfnOutput(this, "ApiUrl", { value: apiUrl.url });
    new CfnOutput(this, "AccessCodeSecret", { value: accessCode.secretName });
  }

  private workflowTask(step: Step, fn: DockerImageFunction, bucket: Bucket): TaskStateBase {
    // A path ending in a file name or its own wildcard is exact; any other is a prefix.
    const keys = (path: string) => (/\*|\.\w+$/.test(path.split("/").pop()!) ? path : `${path}/*`);
    for (const path of step.reads ?? []) {
      fn.addToRolePolicy(new PolicyStatement({ actions: ["s3:GetObject"], resources: [bucket.arnForObjects(keys(path))] }));
    }
    for (const path of [...(step.writes ?? []), ...(step.spends ? ["costs"] : [])]) {
      fn.addToRolePolicy(new PolicyStatement({ actions: ["s3:PutObject"], resources: [bucket.arnForObjects(keys(path))] }));
    }
    const listed = [...(step.spends ? ["costs/*"] : []), ...(step.lists ?? [])];
    if (listed.length) {
      fn.addToRolePolicy(
        new PolicyStatement({
          actions: ["s3:ListBucket"],
          resources: [bucket.bucketArn],
          conditions: { StringLike: { "s3:prefix": listed } },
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
      payload: step.input,
      payloadResponseOnly: true,
      retryOnServiceExceptions: false,
    });
    invoke.addRetry({
      errors: [
        ...FINAL_ERRORS,
        ...(step.timeoutIsFinal ? [LAMBDA_TIMEOUT] : []),
        ...(step.video ? [DEADLINE_REACHED] : []),
      ],
      maxAttempts: 0,
    });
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
