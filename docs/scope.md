# MVP scope: document to narrated explainer videos on AWS

Upload a document and get 1 to 5 narrated explainer videos in Spanish, in the style of NotebookLM, built AWS first: a tool outside AWS enters only through a measured proof of concept that beats the current one in quality or cost, plus a review of what data leaves AWS and what secrets it adds ([SECURITY.md](SECURITY.md#tools-outside-aws)). The MVP is demonstrated live at AWS User Group Pereira on **November 30, 2026**. Code freezes after the User Group review of November 28.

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
| Pacing | A beat visual shows its next stage or highlight at least every 10 seconds. Each beat is read in zones of at most 20 words, and each zone is its own audio. A cycle reads in 10 to 20 seconds, up to 30 to 40 seconds when its concept is dense, so the screen changes with each beat: the situation's scene, the concept's card or map, the consequence's statement. Bullets and the other parts of a card reveal inside its beat without moving. A scene holds its words in its props' short labels, or in the office in a panel beside its figure, in real and legible text; a card holds its text alone on the frame. |
| Beat visuals | A concept map, numbered steps or a table, chosen by the model per beat: a table for comparisons, steps for sequences, a map otherwise. Generated from JSON, rendered with Graphviz and revealed zone by zone in sync with the narration. Once every stage is shown, its nodes or rows are marked in turn. |
| Visual style | One fixed style, with no selector: flat animated vector scenes in the card palette and font, drawn by the `video/` package. The owner replaced the Stable Image illustrations with them on 2026-11-16 ("Reemplazo total"), after the illustrations drew made-up text and cost about 0.32 USD a 5-minute video. One setting per video, chosen by the Plan stage for its document from a closed catalog (office, lab, clinic, classroom, outdoor site, and a generic room when none fits) and kept through every situation. Three characters, female, male and robot, one fixed look each, in four moods: neutral, puzzled, focused and happy. The Plan stage also chooses each video's protagonist, female or male, who appears in every scene of it; a scene may add one companion, the robot when an agent or a tool acts or the other human as a teammate, so at most two characters share the screen. Each scene shows up to 3 of its setting's props, each in one of two states with a short label; the office may show instead one of five panels: a task list of up to 4 items with checks and crosses, code of up to 5 lines of 40 characters, a result (success, failure or warning), a message, and a review comment over up to 3 lines of code. Characters breathe and blink, and panel text types or pops in. |
| Cards | Full frame on the cream background, with no border, in Atkinson Hyperlegible, the projection font the owner picked on 2026-11-06 for every text on screen. Six templates, drawn by `video/`: statement (up to 14 words), hierarchy (a title of up to 8 words, an optional subtitle and text, bullets of up to 8 words), sections, number, comparison of two numbers, and quote with its source. The script uses four of them, built in code from each beat: the opener, each consequence and the closing line are statements; a concept without a map is a hierarchy of its name and point; the summary is a hierarchy listing its concepts; a concept's quote is a quote card, verbatim from the document. Two cards in a row never share a template. Every card is centered on the frame; hierarchies and sections read from the left of their centered block. |
| Deployment | Open source reference architecture, deployed per account. Single-tenant. MIT license. |

### Narrative

Each video opens with a hook, then tells short chained cycles of situation, concept and consequence, in the second person, with no named character. Each later situation mitigates or resolves the consequence before it. Every video ends with a closing: a summary naming the cycles' concepts, then one closing line, read aloud last and shown on its own card. The closing line is a call to action only when the document itself offers the viewer a concrete action, and then it answers the last consequence, which stays open for it. Otherwise it is an achievement line that names what the viewer now knows or has built, such as "Ya sabes cómo funciona X" or "Has construido Y" (owner, 2026-11-27), and the last consequence may simply be the last thing explained. The script records which it wrote. The script asks for 4 to 15 cycles at 3 minutes, 6 to 21 at 4, 7 to 27 at 5 and 15 to 57 at 10: the fewest when every cycle is dense, the most when every one is at its shortest.

| Beat | Purpose | Visual |
|------|---------|--------|
| Opener | A question or a surprising fact from the document, in one line | A statement card of its text |
| Situation | A supposition told to the viewer in plain words, before any term is named; after the first cycle, it answers the consequence before it | A vector scene in the video's setting: its protagonist with up to 3 of the setting's props, each in a state and with a short label; in the office, a panel may show instead |
| Concept | Names the situation and explains it from the document | A card naming it, or its concept map, numbered steps or table when it names 2 or more parts |
| Consequence | What happens if the situation is left as it is; open in the last cycle when the closing is an action | A statement card of one sentence |
| Closing | A summary of the concepts, then an achievement line, or a call to action when the document offers one | A card listing the concepts, then a statement card of the closing line |

Rules:

- The script invents no character and attributes nothing to real people or companies on its own. Technical facts come only from the document. A quote's source names only what the document itself names for it; otherwise it is the video's title.
- A concept may carry a literal quote from the document, in its original language, shown on screen and never read aloud, and every video holds at least one. Code verifies that each quote exists, and a rewrite replaces one that does not. A quote still not found after the last rewrite is removed from its concept, which then shows no quote card, as long as the video keeps a verified quote; a script with none left fails. The quote card names its source after a "~", right-aligned under the quote.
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
| Rendering | Remotion on a container-image Lambda, in chunks of frames, joined with the narration by a Concat step |
| Orchestration | AWS Step Functions Standard: an inline Map over the videos and one over each video's chunks, both with limited concurrency, and a Parallel running Narrate beside Map layout |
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
| A scene names a prop, state or pose its setting lacks, too many props, or a panel that breaks its kind | Drop what does not fit; a scene left with no props shows the setting's default props |
| A quote is not found in the document | Ask each rewrite for a new one; after the last, drop it when the video keeps a verified quote, else fail the script |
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
