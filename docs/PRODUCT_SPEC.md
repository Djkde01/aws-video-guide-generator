# Product spec

You upload a document and get back short narrated videos that explain it, each telling a story around its concepts. It works like the video overviews in NotebookLM, but you run it in your own AWS account and see exactly what each video cost. It is built AWS first: a tool outside AWS enters only through a measured proof of concept that beats the current one in quality or cost, plus a review of what data leaves AWS and what secrets it adds ([SECURITY.md](SECURITY.md#tools-outside-aws)). A voice from ElevenLabs in place of Polly is one such idea for later, not planned.

## The problem

Long documents go unread, and explainer videos are expensive to make. Generative video makes the cost climb quickly. This project tests a cheaper format: animated vector scenes, cards and concept maps drawn in code with a narrated story, which keeps the cost per video low while still holding attention.

## Who it is for

- **Developers at AWS User Group Pereira**, who see it built and generated live, and can learn from the architecture.
- **Anyone who deploys the open source code** in their own AWS account to turn documents into videos.

## What it does

- Accepts a PDF with a text layer, a TXT file or a Markdown file, up to about 50 pages.
- Decides how many videos to make (1 to 5) and how long each should be (3 to 10 minutes).
- Tells each video as a hook, then short chained cycles spoken to the viewer: a situation, the concept from the document that names it, and its consequence, which the next situation answers; it closes with a summary and one line: a call to action when the document offers one, else a line naming what the viewer now knows or has built.
- Narrates in Spanish with one voice, over animated vector scenes, cards and concept maps that reveal zone by zone.
- Sets each video in one place that fits its document, such as a lab for physics or a clinic for health, with one protagonist throughout.
- Shows progress during generation, then a player with the transcript.
- Lists finished videos grouped by document, each with its real cost.

## Success criteria

The product succeeds when:

- Someone can deploy it to a clean AWS account and generate videos from a real document.
- A 5-minute video costs under 1 USD, measured.
- Every technical claim traces back to the document, and each concept carries a literal quote that code has verified.
- The live demo at the meetup finishes, or falls back cleanly to its backup video.

The full checklist is in the [definition of done](scope.md#definition-of-done).

## Non-goals

- A hosted service with accounts or billing. Each deployment serves one owner.
- Generative video, multiple narrators, or languages other than Spanish.
- Reading scanned PDFs.
- Competing with NotebookLM on polish. The goal is to show what a low-cost version takes.

See [scope.md](scope.md#out-of-scope) for the complete list.
