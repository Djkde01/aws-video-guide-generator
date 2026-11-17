# Security

The main risks are unexpected AWS spend, exposed credentials, and public access to uploaded documents. The application is single-tenant and holds no user accounts.

## AWS authorization for agents

Local development does not authorize AWS access. Before calling AWS, an agent needs the owner's explicit authorization of all four:

- The account.
- The named profile.
- The operation, such as a spike or a deployment.
- The spend limit, which is 50 USD, the credits for this project.

Agents do not look for or reuse ambient credentials, sessions or SSO caches. If anything is missing, they ask and stay local.

## Secrets

- No credentials, account IDs, access codes or profile names in the repository, in plans that may be shared, or in logs.
- Local credentials come from `aws login` on a named profile, not from long-lived keys.
- The shared access code lives in AWS Secrets Manager as `VideoGuide-AccessCode`. The stack generates it, so no value reaches the template, and the API reads it once per Lambda instance. A changed code applies from the next cold start.
- The operator policy manages that secret and has no read permission on it. This keeps the code out of an agent's ordinary commands, but it is not a wall: the operator deploys functions that can read it. The owner reads the code as an administrator, and agents ask for it. The browser keeps the code in `sessionStorage`, which ends with the tab. See [the command](DEVELOPMENT_COMMANDS.md#commands-that-change-aws).
- Agents must not write secret values into docs, even as examples.

## Access model

| Surface | Control |
|---------|---------|
| API | A public function URL, with every route behind the shared access code, compared on the server in constant time. A missing or wrong code gets 401 before anything else runs |
| Generation | Daily cap of starts per deployment, counted per UTC day and including failed ones; only the presenter generates during the talk |
| Web app | Private S3 bucket with public access blocked, read only by its CloudFront distribution through origin access control, over HTTPS |
| Videos and documents | Private S3 bucket with public access blocked; playback URLs expire in 1 hour, and upload posts in 5 minutes, for one key and up to the size limit |
| Spend | Budget alert, which notifies but does not stop spending |

A shared code is a demo-level control, and it fits a single-tenant deployment with a daily cap. A deployment open to others needs real authentication first.

## IAM

Each Lambda gets its own role with only what its step needs:

| Step | Permissions |
|------|-------------|
| Extract | Read `uploads/`, write `documents/` |
| Plan | Read `documents/`, invoke the script model, read and write spend records |
| Script | Read `documents/`, write `videos/`, invoke the script model, read and write spend records |
| Illustrate | Read and write `videos/`, invoke the image model, read and write spend records |
| Maps | Read and write `videos/` |
| Narrate | Read and write `videos/`, `polly:SynthesizeSpeech`, read and write spend records |
| Render props | Read `videos/`, write `videos/*/render-props.json` |
| Render (Node, Remotion) | Read `videos/`, write `videos/*/video.mp4`, read and write spend records |
| Store metadata | Read and write `videos/`, read spend records |
| API | Write `uploads/`, read each video's `metadata.json` and `video.mp4`, list `uploads/` and `videos/`, start and read the workflow's executions, read the access code |

Signed URLs act with the API role's permissions, so these also limit what any URL can reach. Scope to prefixes and model ARNs, not `*`. The one exception on a role is `polly:SynthesizeSpeech`, which has no resource to name. The boundary's `kms:Decrypt` also uses `*`, limited to calls through Secrets Manager, and grants nothing by itself. The Marketplace permissions (`aws-marketplace:Subscribe`, `Unsubscribe`, `ViewSubscriptions`) are for the identity making the first invocation of a model sold through Marketplace, such as Stable Image Core. In a new account, make that call as an administrator before narrowing. The operator and application roles do not need them.

### Deployment identity

`infra/iam/` holds two policies, with `ACCOUNT_ID` as a placeholder:

| Policy | Attached to | Limits |
|--------|-------------|--------|
| `video-guide-operator` | The IAM user that deploys | Stacks, roles and resources named `VideoGuide*` or `videoguide*`, this project's bootstrap assets, the chosen models, Polly, and the account's CloudFront distributions and origin access controls, whose IDs are random and cannot be scoped by name |
| `video-guide-boundary` | Every role in the stacks, through `@aws-cdk/core:permissionsBoundary` | What stack roles can ever hold |

Stacks use `CliCredentialsStackSynthesizer`, so CloudFormation acts with the operator's own permissions and the bootstrap roles stay unused. An administrator runs `cdk bootstrap` once, because writing unbounded roles would let the operator grant itself anything: a role whose trust policy names a user in the same account needs no `sts:AssumeRole` on that user.

The project has its own bootstrap, with the qualifier `videoguide` and the stack `CDKToolkit-videoguide`. This leaves any other CDK project in the account untouched: the default bootstrap's assets decide what its administrator role deploys, so the operator must not write to them.

Add a service to the operator and boundary policies when a stack starts using it.

### Destroying the stack

The media bucket and the site bucket must be emptied by hand before `cdk destroy`, so videos and spend records are never lost by accident. The media bucket's spend records go with it, and the code's total restarts at zero. Before the next deploy, add what is left as `spendLimitUsd` to the `context` in `infra/cdk.json`, and commit it, so later deploys keep it. The budget alert only notifies, and it keeps counting either way.

## Untrusted input

- **Uploaded documents** can contain instructions aimed at the model. Treat document text as data in prompts, and treat model output as untrusted: validate it against its schema and verify quotes in code.
- **Concept map labels** come from model output and flow into Graphviz. Escape them, and generate DOT from structured data rather than concatenating raw model text.
- **ffmpeg and Graphviz** receive only files and arguments built by the pipeline. Never pass model text to a shell.
- **Chrome in the Render Lambda** loads only the bundle baked into the image and the media the props name, copied to `/tmp` from the bucket. The props hold text from the script, which React renders as text, never as HTML.
- **PDF parsing** runs on a Lambda with a page and size limit.
- **Uploads** are limited to PDF, TXT and MD. The API checks the name and size before signing, S3 enforces the size through the signed policy, and the extract step checks both again on the stored file.

## Data handling

- Uploaded documents and generated videos stay in the owner's account, with no automatic deletion in the MVP. Do not upload confidential documents to a shared deployment.
- Do not log document text or signed URLs.
- The demo document contains no third-party data, and the owner reviews it before it enters the repository.

## Reporting

This project has no security contact yet. Add one to this page before the repository is made public.
