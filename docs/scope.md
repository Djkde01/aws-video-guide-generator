# MVP scope: document to narrated explainer videos on AWS

Upload a document and get 1 to 5 narrated explainer videos in Spanish, in the style of NotebookLM, built only with AWS services. The MVP is demonstrated live at AWS User Group Pereira on the evening of Monday, **November 23, 2026**. Code freezes on November 20.

The thesis to prove: **a 5-minute explainer video costs under 1 USD on AWS.** This is a measured acceptance criterion, not a marketing claim.

## Definition of done

- [ ] The stack deploys with CDK on a clean AWS account.
- [ ] A document of up to about 50 pages produces 1 to 5 videos of 3 to 10 minutes each.
- [ ] The home page lists videos grouped by document, each with its transcript and real cost.
- [ ] A 5-minute video is measured at under 1 USD.
- [ ] The backup video for the demo is generated.

## What gets built

| Area | Decision |
|------|----------|
| Input | PDF with a text layer, TXT or MD, up to about 50 pages. No OCR. A Word (.docx) upload is rejected with a clear message; its branch exists for later. |
| Output | 1 to 5 MP4 videos of 3 to 10 minutes. The system decides how many and how long. |
| Language | Spanish with one narrator. English documents are narrated in Spanish. |
| Visual format | Narrated slideshow of animated vector scenes, cards and beat visuals. No generative video. |
| Pacing | A beat visual shows its next stage or highlight at least every 10 seconds. Illustrated beats are written as moments of one or two sentences, about 18 to 25 words or 7 to 10 seconds, and each moment is one full frame for as long as its narration is read. The first moment of each anecdote and connection and every 3rd after it shows its scene; the others show a card that restates, in fewer words, what that moment says, so the screen follows the narration, as the owner asked on 2026-11-06. Bullets, sections and the other parts of a card reveal inside its moment without moving. A scene holds its words in a panel beside its characters, in real and legible text; a card holds its text alone on the frame. |
| Beat visuals | A concept map, numbered steps or a table, chosen by the model per beat: a table for comparisons, steps for sequences, a map otherwise. Generated from JSON, rendered with Graphviz and revealed zone by zone in sync with the narration. Once every stage is shown, its nodes or rows are marked in turn. |
| Visual style | One fixed style, with no selector: flat animated vector scenes in the card palette and font, drawn by the `video/` package. The owner replaced the Stable Image illustrations with them on 2026-11-16 ("Reemplazo total"), after the illustrations drew made-up text and cost about 0.32 USD a 5-minute video. One setting, the desk. Three characters, female, male and robot, one fixed look each, in four moods: neutral, puzzled, focused and happy. The script model names the human protagonist once per video, matching the name its anecdote uses; a scene may add one companion, the robot when an agent or a tool acts or the other human as a teammate, so at most two characters share the screen. Five panels: a task list of up to 4 items with checks and crosses, code of up to 5 lines of 40 characters, a result (success, failure or warning), a message, and a review comment over up to 3 lines of code. Characters breathe and blink, and panel text types or pops in. |
| Cards | Full frame on the cream background, with no border, in Atkinson Hyperlegible, the projection font the owner picked on 2026-11-06 for every text on screen. Six templates, picked by the script model per card: statement (up to 14 words, also the opener and the closing), hierarchy (a title of up to 8 words, an optional subtitle and text, up to 3 bullets of up to 8 words), sections (a title, then 2 to 3 headings with descriptions of up to 15 words), number, comparison of two numbers, and quote with its source. Numbers and quotes appear verbatim in the document, or the card is not shown. A card that breaks its template becomes a statement, and two card frames in a row never share a template. A card that cannot be shown leaves its moment showing its own scene. Every card is centered on the frame; hierarchies and sections read from the left of their centered block. |
| Deployment | Open source reference architecture, deployed per account. Single-tenant. MIT license. |

### Narrative

Each video repeats one cycle, about one cycle at 3 minutes and up to three at 10 minutes. The expansion links to the next cycle. Every video ends with a closing: an open question or a concrete action for the viewer that leads to the next session, read aloud last and shown on its own card.

| Beat | Purpose | Visual |
|------|---------|--------|
| Anecdote | Fictional, illustrative story derived from the document's context | Moments: a scene on the first and every 3rd, a card restating its moment on the others |
| Concept | Explanation based on the document | Concept map, numbered steps or table |
| Connection | Ties the concept back to the anecdote | Moments like the anecdote's, with the anecdote's protagonist in its scenes |
| Expansion | Deepens the concept or connects it to a new one | Concept map, numbered steps or table |

Rules:

- Anecdotes are not attributed to real people or companies. Technical facts come only from the document.
- Each concept segment carries a literal quote from the document, in its original language, shown as text below the beat's visual and never read aloud. Code verifies that the quote exists, with one retry.
- Multiple videos form a series: a prior pass splits the topics, each video stands alone, and each opens with a line placing it in the set.

### Web application

- Upload page with an access code.
- Progress view, polling every 5 seconds.
- Player with the transcript below it, instead of subtitles.
- Home page listing videos grouped by document, with the real cost of each.

## Stack

Everything runs in `us-west-2`, the region verified for these models.

| Step | Service or tool |
|------|-----------------|
| Text extraction | pypdf for PDF, a UTF-8 decode for TXT and MD, then one sanitize step in code |
| Script writing | Mistral Large 3 on Amazon Bedrock, with structured output |
| Scenes | Animated vector scenes drawn by the `video/` package from fields the script model fills. They replaced Stable Image Core on 2026-11-16, and the image step and its permission are gone. |
| Concept maps | Graphviz |
| Narration | Amazon Polly generative, es-US, with the voice Pedro, chosen by the owner by ear over Andrés (es-MX), Lupe and Carlos. |
| Rendering | ffmpeg on a container-image Lambda |
| Orchestration | AWS Step Functions Standard, with an inline Map and limited concurrency |
| Storage | Private S3 bucket, with signed URLs |
| Application code | Python Lambdas, React with Vite |
| Web hosting | Private S3 bucket behind CloudFront |
| Infrastructure | CDK in TypeScript |

## Limits and safeguards

| Setting | Default | Live demo |
|---------|---------|-----------|
| Maximum videos per generation | 5 | 1 |
| Maximum minutes per video | 10 | 4 |
| Minimum minutes per video | 3 | 3 |

- API access requires a shared access code, and a daily generation cap applies.
- A budget alert covers the account. It only notifies, and with a delay of hours, so spikes also count their spend in code.
- During the talk, only the presenter generates videos.

## Failure handling

| Failure | Behavior |
|---------|----------|
| Any pipeline step fails or is throttled | Retry with backoff |
| A scene breaks its panel | Show a task list that restates its moment |
| A quote is not found in the document | Retry once |
| A script breaks a rule | Rewrite it once, telling the model which rule it broke |

## Live demo configuration

- Generate one video of up to 4 minutes, about one narrative cycle.
- Start it early in the talk, explain the architecture while it runs, and play it near the end.
- If it has not finished by about minute 30 of the 40-minute slot, switch to the backup.
- The backup is a 5-minute video from the same document, and it carries the measured cost.
- Warm the structured output schema before the talk, because a new schema can take up to about 90 seconds to compile and stays cached for 24 hours.

## Out of scope

| Item | Note |
|------|------|
| Multiple users, billing | The deployment is single-tenant |
| Generative video | Replaced by images with zoom, to keep the cost low |
| OCR and scanned PDFs | Text layer only |
| Other languages, multiple narrators | Spanish with one narrator only |
| Subtitles | The transcript covers this need |
| Style selector | One fixed style |
| Video deletion | No delete button and no automatic expiry |
| Slides, NotebookLM comparison, rehearsal | After the MVP works |
| Sequence diagrams and charts as beat visuals | Sequence layouts read poorly in Graphviz, and charts need a new dependency |

## Assumptions to validate

Rows with a date were checked on AWS. The rest have not been measured yet.

| Assumption | Current estimate | Validated by |
|------------|------------------|--------------|
| Cost of a 5-minute video | 0.35 to 0.90 USD | Measurement in M4 |
| Cost of a 10-minute video | 0.61 to 1.79 USD | Measurement in M4 |
| Warm generation time for 5 minutes | 3 to 5 minutes | Spike in M1 |
| Warm generation time for 4 minutes | 2 to 3 minutes, derived from the line above | Rehearsal of the demo configuration |
| Stable Image Core keeps a consistent style | Yes, after fixing the style text and a negative prompt | Four samples on 2026-11-04; check again in the first full video |
| Image resolution on Bedrock reaches 1080p | Yes: Core returned 2016x1152 for 16:9, which is 7:4, so rendering crops it | Spike on 2026-11-04 |
| Graphviz and ffmpeg package and run well on Lambda | Yes: an 80-second 1080p clip took 49 seconds | Spike on 2026-11-04 |
| Mistral Large 3 writes good Spanish scripts on every run | One good run, and the first run needed stricter rules. Code rejects scripts off target or with text not meant to be read | First full video in M2 |
| Spanish quality of Polly is good enough | Yes: the owner chose Andrés by ear on 2026-11-04 | Listening test in M1 |
| AWS credits cover Marketplace-billed models | Bedrock is listed in the credit terms; Marketplace is not confirmed | First invoice lines in the Billing console |
