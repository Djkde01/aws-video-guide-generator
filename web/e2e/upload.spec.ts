import { expect, type Page, test } from "@playwright/test";

const CODE = "the-access-code";
const GENERATION = "a".repeat(32);
const DOCUMENT_KEY = `uploads/${GENERATION}/guide.md`;
const S3_URL = "https://s3.test/";

const video = (position: number) => ({
  video_id: `${GENERATION}-${position}`,
  title: `Part ${position} of the guide`,
  position,
  total: 2,
  document_id: GENERATION,
  document_name: "guide.md",
  duration_seconds: 300,
  cost_usd: "0.75",
  created_at: "2026-11-04T10:00:00+00:00",
});

interface Backend {
  status: Record<string, unknown>;
  statusCalls: number;
  uploadRequests: unknown[];
  s3Bodies: string[];
  generationRequests: unknown[];
}

async function fakeBackend(page: Page): Promise<Backend> {
  const backend: Backend = {
    status: { status: "RUNNING", step: "IngestText", videos_total: null, videos: [] },
    statusCalls: 0,
    uploadRequests: [],
    s3Bodies: [],
    generationRequests: [],
  };
  const guarded = (handler: (route: Parameters<Parameters<Page["route"]>[1]>[0]) => unknown) =>
    (route: Parameters<Parameters<Page["route"]>[1]>[0]) =>
      route.request().headers()["x-access-code"] === CODE
        ? handler(route)
        : route.fulfill({ status: 401, json: { message: "The access code is wrong." } });
  await page.route("**/videos", guarded((route) => route.fulfill({ json: { videos: [] } })));
  await page.route(
    "**/uploads",
    guarded((route) => {
      backend.uploadRequests.push(route.request().postDataJSON());
      return route.fulfill({
        status: 201,
        json: { document_key: DOCUMENT_KEY, upload_url: S3_URL, fields: { key: DOCUMENT_KEY, policy: "signed" } },
      });
    }),
  );
  await page.route(S3_URL, (route) => {
    backend.s3Bodies.push(route.request().postData() ?? "");
    return route.fulfill({ status: 204, headers: { "access-control-allow-origin": "*" } });
  });
  await page.route(
    "**/generations",
    guarded((route) => {
      backend.generationRequests.push(route.request().postDataJSON());
      return route.fulfill({ status: 202, json: { generation_id: GENERATION } });
    }),
  );
  await page.route(
    `**/generations/${GENERATION}`,
    guarded((route) => {
      backend.statusCalls += 1;
      return route.fulfill({ json: backend.status });
    }),
  );
  return backend;
}

async function enterCode(page: Page, code: string) {
  await page.getByLabel("Access code").fill(code);
  await page.getByRole("button", { name: "Enter" }).click();
}

async function chooseAndGenerate(page: Page, name = "guide.md") {
  await page.getByLabel("Document").setInputFiles({
    name,
    mimeType: "text/markdown",
    buffer: Buffer.from("Tests come first in this guide."),
  });
  await page.getByRole("button", { name: "Generate videos" }).click();
}

test("AC-web-upload-progress: the code and a document lead to progress every 2 seconds until done", async ({ page }) => {
  const backend = await fakeBackend(page);
  await page.clock.install();

  await test.step("enter the access code", async () => {
    await page.goto("/#/new");
    await enterCode(page, CODE);
  });

  await test.step("upload a document straight to S3 and start it", async () => {
    await page.clock.pauseAt(Date.now() + 60_000);
    await chooseAndGenerate(page);
    await expect(page.getByText("Reading the document")).toBeVisible();
    expect(backend.uploadRequests).toEqual([{ filename: "guide.md", size: 31 }]);
    expect(backend.s3Bodies[0]).toContain(DOCUMENT_KEY);
    expect(backend.s3Bodies[0]).toContain("signed");
    expect(backend.s3Bodies[0]).toContain("Tests come first in this guide.");
    expect(backend.generationRequests).toEqual([{ document_key: DOCUMENT_KEY }]);
  });

  await test.step("wait 2 seconds for the next poll, and no less", async () => {
    backend.status = { status: "RUNNING", step: "Narrate", videos_total: 2, videos: [video(1)] };
    const before = backend.statusCalls;
    await page.clock.runFor(1_900);
    await expect(page.getByText("Reading the document")).toBeVisible();
    expect(backend.statusCalls).toBe(before);
    await page.clock.runFor(100);
    await expect(page.getByText("Recording the narration")).toBeVisible();
    await expect(page.getByText("1 of 2 videos ready")).toBeVisible();
    expect(backend.statusCalls).toBe(before + 1);
  });

  await test.step("reach done, with a link to each video, and stop polling", async () => {
    backend.status = { status: "SUCCEEDED", videos_total: 2, videos: [video(1), video(2)] };
    await page.clock.runFor(2_000);
    await expect(page.getByRole("heading", { name: "Done" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Part 2 of the guide" })).toHaveAttribute(
      "href",
      `#/videos/${GENERATION}-2`,
    );
    const finished = backend.statusCalls;
    await page.clock.runFor(30_000);
    expect(backend.statusCalls).toBe(finished);
  });
});

// Every task state of the workflow, in the order a generation reaches them, as the API reports them.
const WORKFLOW_STEPS: [string, string][] = [
  ["IngestText", "Reading the document"],
  ["IngestPdf", "Reading the document"],
  ["IngestDocx", "Reading the document"],
  ["Sanitize", "Reading the document"],
  ["Plan", "Planning the series"],
  ["Script", "Writing the script"],
  ["Narrate", "Recording the narration"],
  ["Maps", "Recording the narration"],
  ["RenderProps", "Assembling the scenes"],
  ["Render", "Rendering the video"],
  ["Concat", "Joining the video"],
];

test("AC-web-step-labels: the page names every workflow step while a generation runs", async ({ page }) => {
  const backend = await fakeBackend(page);
  backend.status = { status: "RUNNING", step: WORKFLOW_STEPS[0][0], videos_total: null, videos: [] };
  await page.clock.install();

  await test.step("start a generation", async () => {
    await page.goto("/#/new");
    await enterCode(page, CODE);
    await page.clock.pauseAt(Date.now() + 60_000);
    await chooseAndGenerate(page);
  });

  for (const [step, label] of WORKFLOW_STEPS) {
    await test.step(`the API reports ${step}`, async () => {
      backend.status = { status: "RUNNING", step, videos_total: null, videos: [] };
      const before = backend.statusCalls;
      await page.clock.runFor(2_000);
      await expect.poll(() => backend.statusCalls).toBeGreaterThan(before);
      await expect(page.getByRole("status")).toHaveText(label);
      await expect(page.getByText("Working")).toHaveCount(0);
    });
  }
});

test("AC-web-rejects-code: a wrong code shows an error and uploads nothing", async ({ page }) => {
  const backend = await fakeBackend(page);

  await test.step("enter a wrong code", async () => {
    await page.goto("/#/new");
    await enterCode(page, "wrong");
  });

  await test.step("see the error, with no way to upload", async () => {
    await expect(page.getByRole("alert")).toContainText("That code did not work.");
    await expect(page.getByLabel("Document")).toHaveCount(0);
    expect(backend.uploadRequests).toEqual([]);
    expect(backend.s3Bodies).toEqual([]);
    expect(backend.generationRequests).toEqual([]);
  });
});

test("a document the server refuses shows why, and starts nothing", async ({ page }) => {
  const backend = await fakeBackend(page);
  await page.route("**/uploads", (route) =>
    route.fulfill({ status: 400, json: { message: "Upload a PDF, TXT or MD file." } }),
  );
  await page.goto("/#/new");
  await enterCode(page, CODE);

  // A name the browser's own check lets through, so the API's answer is what refuses it.
  await chooseAndGenerate(page, "guide.md");

  await expect(page.getByRole("alert")).toHaveText("Upload a PDF, TXT or MD file.");
  expect(backend.s3Bodies).toEqual([]);
  expect(backend.generationRequests).toEqual([]);
});

test("an upload S3 refuses shows an error, and starts nothing", async ({ page }) => {
  const backend = await fakeBackend(page);
  await page.route(S3_URL, (route) =>
    route.fulfill({ status: 403, headers: { "access-control-allow-origin": "*" }, body: "denied" }),
  );
  await page.goto("/#/new");
  await enterCode(page, CODE);

  await chooseAndGenerate(page);

  await expect(page.getByRole("alert")).toContainText("could not be uploaded");
  expect(backend.generationRequests).toEqual([]);
});

test("the daily cap is shown when a start is refused", async ({ page }) => {
  await fakeBackend(page);
  await page.route("**/generations", (route) =>
    route.fulfill({ status: 429, json: { message: "The daily limit of generations was reached." } }),
  );
  await page.goto("/#/new");
  await enterCode(page, CODE);

  await chooseAndGenerate(page);

  await expect(page.getByRole("alert")).toContainText("Today's limit of 5 generations was reached.");
});

test("a rejected document ends progress with its reason", async ({ page }) => {
  const backend = await fakeBackend(page);
  backend.status = {
    status: "FAILED",
    error: "DocumentRejected",
    message: "The PDF has no text.",
    videos_total: null,
    videos: [],
  };
  await page.goto("/#/new");
  await enterCode(page, CODE);

  await chooseAndGenerate(page);

  await expect(page.getByRole("alert")).toContainText("The PDF has no text.");
});

test("the spend limit ends progress with a plain reason", async ({ page }) => {
  const backend = await fakeBackend(page);
  backend.status = { status: "FAILED", error: "SpendLimitExceeded", videos_total: null, videos: [] };
  await page.goto("/#/new");
  await enterCode(page, CODE);

  await chooseAndGenerate(page);

  await expect(page.getByRole("alert")).toContainText("The spend limit for this demo was reached, so the generation stopped.");
});

test("reloading during progress keeps the code and the generation", async ({ page }) => {
  await fakeBackend(page);
  await page.goto("/#/new");
  await enterCode(page, CODE);
  await chooseAndGenerate(page);
  await expect(page.getByText("Reading the document")).toBeVisible();

  await page.reload();

  await expect(page.getByText("Reading the document")).toBeVisible();
  await expect(page.getByLabel("Access code")).toHaveCount(0);
});

test("a code that stops working returns to the code form", async ({ page }) => {
  await fakeBackend(page);
  await page.goto("/#/new");
  await enterCode(page, CODE);
  await chooseAndGenerate(page);
  await expect(page.getByText("Reading the document")).toBeVisible();
  await page.route(`**/generations/${GENERATION}`, (route) => route.fulfill({ status: 401, json: {} }));

  await page.reload();

  await expect(page.getByLabel("Access code")).toBeVisible();
});

test("a code that stops working during an upload returns to the code form", async ({ page }) => {
  const backend = await fakeBackend(page);
  await page.goto("/#/new");
  await enterCode(page, CODE);
  await page.route("**/uploads", (route) =>
    route.fulfill({ status: 401, json: { message: "The access code is wrong." } }),
  );

  await chooseAndGenerate(page);

  await expect(page.getByLabel("Access code")).toBeVisible();
  expect(backend.s3Bodies).toEqual([]);
  await page.reload();
  await expect(page.getByLabel("Access code")).toBeVisible();
});

test("a failed generation does not say it is still generating", async ({ page }) => {
  const backend = await fakeBackend(page);
  backend.status = { status: "FAILED", error: "ValueError", videos_total: null, videos: [] };
  await page.goto("/#/new");
  await enterCode(page, CODE);

  await chooseAndGenerate(page);

  await expect(page.getByRole("heading", { name: "Generation stopped" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Generating videos" })).toHaveCount(0);
});

test("moving to another generation drops what the last one showed", async ({ page }) => {
  const backend = await fakeBackend(page);
  backend.status = { status: "SUCCEEDED", videos_total: 2, videos: [video(1), video(2)] };
  await page.goto(`/#/generations/${GENERATION}`);
  await enterCode(page, CODE);
  await expect(page.getByRole("heading", { name: "Done" })).toBeVisible();
  await page.route(`**/generations/${"b".repeat(32)}`, (route) =>
    route.fulfill({ status: 404, json: { message: "There is no such generation." } }),
  );

  await page.evaluate((id) => (window.location.hash = `#/generations/${id}`), "b".repeat(32));

  // Five polls, 2 seconds apart, because a new generation can briefly read as missing.
  await expect(page.getByRole("alert")).toContainText("This generation was not found", { timeout: 15_000 });
  await expect(page.getByRole("heading", { name: "Done" })).toHaveCount(0);
});

test("polling gives up with an error after repeated failures", async ({ page }) => {
  await fakeBackend(page);
  await page.clock.install();
  await page.goto("/#/new");
  await enterCode(page, CODE);
  await page.clock.pauseAt(Date.now() + 60_000);
  await chooseAndGenerate(page);
  await expect(page.getByText("Reading the document")).toBeVisible();
  let failures = 0;
  await page.route(`**/generations/${GENERATION}`, (route) => {
    failures += 1;
    return route.fulfill({ status: 502, body: "bad gateway" });
  });

  // A minute of polls, 2 seconds apart.
  for (let poll = 0; poll < 30; poll += 1) {
    await page.clock.runFor(2_000);
    await expect.poll(() => failures).toBeGreaterThan(poll);
  }

  await expect(page.getByRole("alert")).toContainText("Lost contact with the server.");
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
  const stopped = failures;
  await page.clock.runFor(30_000);
  expect(failures).toBe(stopped);
});

test("a new generation that first reads as missing keeps showing progress", async ({ page }) => {
  const backend = await fakeBackend(page);
  await page.clock.install();
  await page.goto("/#/new");
  await enterCode(page, CODE);
  await page.clock.pauseAt(Date.now() + 60_000);
  let polls = 0;
  await page.route(`**/generations/${GENERATION}`, (route) => {
    polls += 1;
    // Two, because React's development mode runs the first poll twice and drops the first answer.
    return polls <= 2
      ? route.fulfill({ status: 404, json: { message: "There is no such generation." } })
      : route.fulfill({ json: backend.status });
  });

  await chooseAndGenerate(page);
  await expect.poll(() => polls).toBe(2);
  await page.clock.runFor(2_000);

  await expect(page.getByText("Reading the document")).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("one good poll restarts the count of failures", async ({ page }) => {
  const backend = await fakeBackend(page);
  await page.clock.install();
  await page.goto("/#/new");
  await enterCode(page, CODE);
  await page.clock.pauseAt(Date.now() + 60_000);
  await chooseAndGenerate(page);
  await expect(page.getByText("Reading the document")).toBeVisible();
  let polls = 0;
  await page.route(`**/generations/${GENERATION}`, (route) => {
    polls += 1;
    return polls === 30
      ? route.fulfill({ json: backend.status })
      : route.fulfill({ status: 502, body: "bad gateway" });
  });

  for (let poll = 0; poll < 59; poll += 1) {
    await page.clock.runFor(2_000);
    await expect.poll(() => polls).toBeGreaterThan(poll);
  }

  // Polling went on past 30 failures in all, because the answer in between restarted the count.
  const before = polls;
  await page.clock.runFor(2_000);
  await expect.poll(() => polls).toBeGreaterThan(before);
});

test("a page that is not the API does not pass as accepting the code", async ({ page }) => {
  await page.route("**/videos", (route) =>
    route.fulfill({ contentType: "text/html", body: "<!doctype html><title>Not the API</title>" }),
  );
  await page.goto("/");

  await enterCode(page, CODE);

  await expect(page.getByRole("alert")).toContainText("Video Guide is not answering right now.");
  await expect(page.getByLabel("Access code")).toBeVisible();
});
