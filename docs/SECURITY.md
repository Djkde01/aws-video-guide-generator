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

| Step | Permissions in the media bucket, and beyond it |
|------|------|
| IngestText, IngestPdf | Read `uploads/*`, write `documents/*/raw.txt` |
| IngestDocx | Nothing: it rejects every Word file before reading it |
| Sanitize | Read `documents/*/raw.txt`, write `documents/*/text.txt` and `documents/*/meta/ingest.json` |
| Plan | Read `documents/*/text.txt`, write `documents/*/plan.json` and `documents/*/meta/plan.json`, invoke the script model, read and write spend records |
| Script | Read `documents/*/text.txt` and `documents/*/plan.json`, write `videos/*/script.json` and `videos/*/meta/script.json`, invoke the script model, read and write spend records |
| Narrate | Read `videos/*/script.json`, write `videos/*/audio/*`, `videos/*/timing.json` and `videos/*/meta/narrate.json`, `polly:SynthesizeSpeech`, read and write spend records |
| Maps (Map layout) | Read `videos/*/script.json`, write `videos/*/layout.json` and `videos/*/meta/layout.json` |
| RenderProps (Assemble) | Read `videos/*/script.json`, `timing.json` and `layout.json`, write `videos/*/render-props.json` and `videos/*/meta/assemble.json` |
| Render (Node, Remotion) | Read `videos/*/render-props.json`, write `videos/*/chunks/*`, read and write spend records |
| Concat (Node, Render image) | Read `videos/*/render-props.json`, `videos/*/chunks/*` and `videos/*/audio/*`, list `videos/*/chunks/`, write `videos/*/video.mp4` and `videos/*/meta/concat.json`, read and write spend records |
| API | Write `uploads/*`; read `videos/*/metadata.json`, `videos/*/video.mp4`, `videos/*/meta/*.json` and `documents/*/meta/*.json`; list `uploads/`, `videos/`, `costs/` and `documents/*/meta/`; start and read the workflow's executions; read the access code |

Reading spend records is listing `costs/`, because each record holds its amount in its key. A policy cannot name the video a run is for, so `*` in a key pattern stands for any document or video id: a stage's role reaches the same file of every video, never another stage's file. Concat lists any video's chunks for the same reason. Every grant, and the boundary's room for it, is asserted in `infra/test/iam-policies.test.ts`.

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
- **Setting, prop, state and pose names** are model output, or come from a stored plan or script. They only ever select from the closed catalog (`video/src/settings.json`): the pipeline and `video/src/catalog.ts` compare each name with the catalog's ids and keep the catalog's own string, so a name never becomes a key, a path, a URL or a lookup outside it, and anything else is dropped or falls back. A prop's label is text, cut to the catalog's limit, and reaches the scene only as a React text node.
- **Concept map labels** come from model output and flow into Graphviz. Escape them, and generate DOT from structured data rather than concatenating raw model text.
- **ffmpeg and Graphviz** receive only files and arguments built by the pipeline. Never pass model text to a shell.
- **Chrome in the Render Lambda** loads only the bundle baked into the image and the media the props name, copied to `/tmp` from the bucket. The props hold text from the script, which React renders as text, never as HTML.
- **PDF parsing** runs on a Lambda with a page and size limit.
- **Metadata fragments** are untrusted input to the API, which merges a video's record from them. The route checks each id's shape, and `stage.meta_key` validates every owner id before any S3 call. A fragment that is missing or malformed hides only its own video. The signed URL may only point at the video's own file: a record, from fragments or from a legacy `metadata.json`, whose `video_key` is not `videos/<id>/video.mp4` is never signed.
- **Evaluator remarks** are model output. They go back to the script and plan models only as data, inside a delimited block (`model_call.data_block`), never as rules.
- **Prompt files** are filled with `prompts.fill` in one pass, so a value, such as model output, is never scanned again and a `{name}` inside it stays text.
- **Uploads** are limited to PDF, TXT and MD. The API checks the name and size before signing, S3 enforces the size through the signed policy, and the workflow's `Ingest` Choice sends any other extension to a `DocumentRejected` failure, while each ingest branch checks the size again on the stored file.

## Data handling

- Uploaded documents and generated videos stay in the owner's account, with no automatic deletion in the MVP. Do not upload confidential documents to a shared deployment.
- Do not log document text or signed URLs.
- The demo document contains no third-party data, and the owner reviews it before it enters the repository.

## Tools outside AWS

The stack is AWS first (owner, 2026-12-09). Before a tool outside AWS replaces one in the pipeline, its proof of concept is measured against the current one, and this review is written down beside it:

- What data leaves AWS: which document text, script, audio or video reaches the tool, and whether the provider keeps or trains on it.
- What secrets it adds: each API key, where it is stored (never in the repository or a Lambda environment variable in plain text) and which role reads it.
- What the IAM and network change: new egress, new permissions, and how the stack still deploys from a clean account.

## Reporting

Report a vulnerability in private, not in a public issue: use GitHub's private vulnerability reporting on this repository (Security, then Report a vulnerability), or write to the maintainer through the contact page at https://sergioestrella.com/enlaces/. Say what you found, how to reproduce it and what it lets someone do. This is a demo project maintained by one person, so expect an answer within a few days.
