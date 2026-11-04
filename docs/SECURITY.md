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
- The shared access code lives in AWS Secrets Manager or SSM Parameter Store, and is not a CDK literal. The choice is made when the API is built.
- Agents must not write secret values into docs, even as examples.

## Access model

| Surface | Control |
|---------|---------|
| API | Shared access code, compared on the server |
| Generation | Daily cap per deployment; only the presenter generates during the talk |
| Videos and documents | Private S3 bucket with public access blocked; expiring signed URLs |
| Spend | Budget alert, which notifies but does not stop spending |

A shared code is a demo-level control, and it fits a single-tenant deployment with a daily cap. A deployment open to others needs real authentication first.

## IAM

Each Lambda gets its own role with only what its step needs:

| Step | Permissions |
|------|-------------|
| Text extraction | Read the upload prefix, write the text prefix |
| Script generation | `bedrock:InvokeModel` on the chosen inference profile and foundation models |
| Illustrations | `bedrock:InvokeModel` on the chosen image models, write the media prefix |
| Narration | `polly:SynthesizeSpeech`, write the media prefix |
| Rendering | Read the media prefix, write the video prefix |

Scope to prefixes and model ARNs, not `*`. The Marketplace permissions (`aws-marketplace:Subscribe`, `Unsubscribe`, `ViewSubscriptions`) are for the identity making the first invocation of each model, and application roles do not need them afterward.

## Untrusted input

- **Uploaded documents** can contain instructions aimed at the model. Treat document text as data in prompts, and treat model output as untrusted: validate it against its schema and verify quotes in code.
- **Concept map labels** come from model output and flow into Graphviz. Escape them, and generate DOT from structured data rather than concatenating raw model text.
- **ffmpeg and Graphviz** receive only files and arguments built by the pipeline. Never pass model text to a shell.
- **PDF parsing** runs on a Lambda with a page and size limit.
- **Uploads** are limited to PDF, TXT and MD, with a size limit enforced on the server.

## Data handling

- Uploaded documents and generated videos stay in the owner's account, with no automatic deletion in the MVP. Do not upload confidential documents to a shared deployment.
- Do not log document text or signed URLs.
- The demo document contains no third-party data, and the owner reviews it before it enters the repository.

## Reporting

This project has no security contact yet. Add one to this page before the repository is made public.
