import { execFileSync } from "node:child_process";
import { closeSync, openSync, ftruncateSync } from "node:fs";
import { expect, type Page, type Route, test } from "@playwright/test";

// The designs are 1440 px wide, so the screenshots compare one to one.
test.use({ viewport: { width: 1440, height: 1024 } });

const CODE = "the-access-code";
const T0 = Date.parse("2026-11-28T10:00:00Z");
const at = (seconds: number) => new Date(T0 + seconds * 1000).toISOString();
const S3_URL = "https://s3.test/";
const VIDEO_URL = "https://s3.test/video.mp4?X-Amz-Expires=3600&try=1";
const FRESH_VIDEO_URL = "https://s3.test/video.mp4?X-Amz-Expires=3600&try=2";
const id = (letter: string) => letter.repeat(32);
const VIDEO_1 = "Cómo funciona el imán de una resonancia";
const VIDEO_2 = "Por qué el helio debe estar tan frío";

const summary = (document: string, name: string, position: number, total: number, title: string, seconds: number, cost: string) => ({
  video_id: `${id(document)}-${position}`,
  title,
  position,
  total,
  document_id: id(document),
  document_name: name,
  duration_seconds: seconds,
  cost_usd: cost,
  created_at: at(500),
});

const VIDEOS = [
  summary("a", "mri-magnet.md", 1, 2, VIDEO_1, 215, "0.16"),
  summary("a", "mri-magnet.md", 2, 2, VIDEO_2, 178, "0.14"),
  summary("b", "aws-lambda-intro.pdf", 1, 1, "Qué pasa cuando llamas a una función Lambda", 242, "0.19"),
];

const DETAILS = {
  ...VIDEOS[0],
  transcript:
    "Imagina que entras a una sala y te piden quitarte el reloj, las llaves y hasta la tarjeta del banco. ¿Por qué tanto cuidado con un aparato que solo toma fotos?\n\nEse aparato es una resonancia magnética, y su corazón es un imán enorme que nunca se apaga.",
  video_url: VIDEO_URL,
  url_expires_in: 3600,
};

type State = "done" | "running" | "pending" | "failed" | "stopped";
const LABELS: [string, string][] = [
  ["ingest", "Reading the document"],
  ["plan", "Planning the series"],
  ["script", "Writing the script"],
  ["narrate", "Recording the narration"],
  ["assemble", "Assembling the scenes"],
  ["render", "Rendering the video"],
  ["concat", "Joining the video"],
];

/** The seven steps as progress.py reports them, failed and stopped messages quoting the error name. */
function steps(states: State[], error = "") {
  return LABELS.map(([step, label], index) => ({
    step,
    label,
    state: states[index],
    message:
      states[index] === "done"
        ? "Done"
        : states[index] === "pending"
          ? "Waiting"
          : states[index] === "running"
            ? label
            : `${label} ${states[index]} (${error})`,
  }));
}

const stoppedRun = (error: string, states: State[], fields: object = {}) => ({
  status: "FAILED",
  error,
  videos_total: null,
  videos: [],
  started_at: at(0),
  stopped_at: at(147),
  progress: { percent: null, step: null, message: `Reading the document failed (${error})`, steps: steps(states, error), videos: [] },
  ...fields,
});

const RUNNING = {
  status: "RUNNING",
  step: "Narrate",
  videos_total: null,
  videos: [VIDEOS[0]],
  started_at: at(0),
  progress: {
    percent: 44,
    step: "narrate",
    message: "Recording the narration, video 2 of 2",
    steps: steps(["done", "done", "done", "running", "done", "running", "pending"]),
    videos: [
      { video_id: VIDEOS[0].video_id, title: VIDEO_1, position: 1, percent: 100, step: null, message: "Ready", steps: [] },
      { video_id: VIDEOS[1].video_id, title: VIDEO_2, position: 2, percent: 38, step: "narrate", message: "Recording the narration", steps: [] },
    ],
  },
};

const RENDER_FAILED = stoppedRun("States.TaskFailed", ["done", "done", "done", "done", "done", "failed", "pending"], {
  videos: [VIDEOS[0]],
  progress: {
    percent: null,
    step: "render",
    message: "Rendering the video failed (States.TaskFailed)",
    steps: steps(["done", "done", "done", "done", "done", "failed", "pending"], "States.TaskFailed"),
    videos: [
      { video_id: VIDEOS[0].video_id, title: VIDEO_1, position: 1, percent: null, step: null, message: "Ready", steps: [] },
      {
        video_id: VIDEOS[1].video_id,
        title: VIDEO_2,
        position: 2,
        percent: null,
        step: "render",
        message: "Rendering the video stopped (States.TaskFailed)",
        steps: [],
      },
    ],
  },
});

type Handler = (route: Route) => Promise<unknown> | unknown;
const json = (body: unknown, status = 200): Handler => (route) => route.fulfill({ status, json: body });

/** A fake API whose answers each step swaps; it counts every call by path. */
async function fakeApi(page: Page) {
  const calls: Record<string, number> = {};
  const answers: Record<string, Handler> = {
    "/videos": json({ videos: VIDEOS }),
    "/uploads": json({ document_key: `uploads/${id("c")}/mri-magnet.md`, upload_url: S3_URL, fields: { key: "k" } }, 201),
    s3: (route) => route.fulfill({ status: 204, headers: { "access-control-allow-origin": "*" } }),
    "/generations": json({ generation_id: id("c") }, 202),
  };
  const serve = (key: string, fallback?: Handler) => async (route: Route) => {
    calls[key] = (calls[key] ?? 0) + 1;
    const handler = answers[key] ?? fallback ?? json({ message: "There is no such generation." }, 404);
    return handler(route);
  };
  await page.route("**/videos", serve("/videos"));
  await page.route("**/uploads", serve("/uploads"));
  await page.route(S3_URL, serve("s3"));
  await page.route("**/generations", serve("/generations"));
  await page.route(/\/generations\/[0-9a-f]{32}$/, (route) => serve(new URL(route.request().url()).pathname)(route));
  await page.route(/\/videos\/[0-9a-f]{32}-\d+$/, (route) => serve(new URL(route.request().url()).pathname)(route));
  return { answers, calls };
}

/** Holds an answer back until `release` is called. */
function held(answer: Handler) {
  let release = () => {};
  const gate = new Promise<void>((resolve) => (release = resolve));
  return { handler: (async (route) => gate.then(() => answer(route))) as Handler, release: () => release() };
}

async function shot(page: Page, name: string) {
  const directory = process.env.STATES_SCREENSHOT_DIR;
  if (directory) await page.screenshot({ path: `${directory}/${name}.png`, fullPage: true });
}

test("AC-web-states: every page shows each of its states, naming what happened and what to do", async ({ page }, testInfo) => {
  const { answers, calls } = await fakeApi(page);
  const enter = page.getByRole("button", { name: "Enter" });
  const code = page.getByLabel("Access code");
  await page.clock.install({ time: T0 });

  await test.step("access code: checking, then a wrong code with the next step", async () => {
    const wrong = held(json({ message: "The access code is wrong." }, 401));
    answers["/videos"] = wrong.handler;
    await page.goto("/");
    await code.fill("not-the-code");
    await enter.click();
    await expect(page.getByRole("button", { name: "Checking" })).toBeDisabled();
    wrong.release();
    await expect(page.getByRole("alert")).toContainText("That code did not work.");
    await expect(page.getByRole("alert")).toContainText("Check it and try again, or ask the presenter for the code.");
    await expect(code).toHaveAttribute("aria-invalid", "true");
    await expect(code).toBeFocused();
    await expect(enter).toBeEnabled();
    await shot(page, "access-code-wrong");
  });

  await test.step("access code: the server cannot be reached, or does not answer", async () => {
    answers["/videos"] = (route) => route.abort("internetdisconnected");
    await enter.click();
    await expect(page.getByRole("alert")).toContainText("Could not reach Video Guide.");
    await expect(page.getByRole("alert")).toContainText("Check the internet connection and press Enter again.");
    await shot(page, "access-code-unreachable");

    answers["/videos"] = json({ message: "Service Unavailable" }, 503);
    await enter.click();
    await expect(page.getByRole("alert")).toContainText("Video Guide is not answering right now.");
    await expect(page.getByRole("alert")).toContainText("Wait a moment and press Enter again.");
    await expect(page.getByText("Service Unavailable")).toHaveCount(0);
    await shot(page, "access-code-server-error");
  });

  await test.step("home: loading keeps the page, then the list", async () => {
    answers["/videos"] = json({ videos: VIDEOS });
    await code.fill(CODE);
    await enter.click();
    await expect(page.getByRole("heading", { name: "mri-magnet.md" })).toBeVisible();

    const slow = held(json({ videos: VIDEOS }));
    answers["/videos"] = slow.handler;
    await page.reload();
    await expect(page.getByRole("status")).toHaveText("Loading the videos");
    await expect(page.getByRole("heading", { name: "Your videos" })).toBeVisible();
    await expect(page.getByRole("link", { name: "New videos" })).toBeVisible();
    await shot(page, "home-loading");
    slow.release();
    await expect(page.getByRole("heading", { name: "mri-magnet.md" })).toBeVisible();
  });

  await test.step("home: a list that cannot load, then Try again", async () => {
    answers["/videos"] = json({ message: "Internal Server Error" }, 500);
    await page.reload();
    await expect(page.getByRole("alert")).toContainText("The videos could not be loaded.");
    await expect(page.getByRole("alert")).toContainText("Check the connection and try again.");
    await expect(page.getByText("Internal Server Error")).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "Your videos" })).toBeVisible();
    await shot(page, "home-load-failed");
    answers["/videos"] = json({ videos: VIDEOS });
    await page.getByRole("button", { name: "Try again" }).click();
    await expect(page.getByRole("heading", { name: "mri-magnet.md" })).toBeVisible();
    await expect(page.getByRole("alert")).toHaveCount(0);
  });

  await test.step("home: offline shows a notice, which goes once back online", async () => {
    await page.context().setOffline(true);
    await expect(page.getByRole("alert")).toHaveText(
      "You are offline. Videos and uploads need the internet; this page reconnects on its own.",
    );
    await shot(page, "home-offline");
    await page.context().setOffline(false);
    await expect(page.getByRole("alert")).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "mri-magnet.md" })).toBeVisible();
  });

  const picker = page.getByLabel("Document");
  const generate = page.getByRole("button", { name: "Generate videos" });
  const fileError = page.locator("#document-error");

  await test.step("upload: an unsupported, too large or empty file is refused before any request", async () => {
    await page.evaluate(() => (window.location.hash = "#/new"));
    const requests: string[] = [];
    const record = (request: { url: () => string }) => {
      const url = request.url();
      if (!/\/(src|@vite|@react-refresh|@fs|node_modules)\//.test(url)) requests.push(url);
    };
    page.on("request", record);

    await picker.setInputFiles({ name: "notes.docx", mimeType: "application/octet-stream", buffer: Buffer.alloc(48 * 1024, 1) });
    await expect(fileError).toHaveText("This file type is not supported. Choose a PDF, TXT or MD file.");
    await expect(fileError).toHaveAttribute("role", "alert");
    await expect(page.getByText("notes.docx")).toBeVisible();
    await expect(picker).toHaveAttribute("aria-invalid", "true");
    await expect(generate).toBeDisabled();
    await expect(page.getByText("Status, in order:")).toBeVisible();
    await shot(page, "upload-unsupported-type");

    const large = testInfo.outputPath("annual-report.pdf");
    const file = openSync(large, "w");
    ftruncateSync(file, Math.round(31.2 * 1024 * 1024));
    closeSync(file);
    await picker.setInputFiles(large);
    await expect(fileError).toHaveText("This file is 31.2 MB. The limit is 25 MB. Choose a smaller file.");
    await expect(generate).toBeDisabled();
    await shot(page, "upload-too-large");

    await picker.setInputFiles({ name: "empty.md", mimeType: "text/markdown", buffer: Buffer.alloc(0) });
    await expect(fileError).toHaveText("This file is empty. Choose a file with text in it.");
    await expect(generate).toBeDisabled();

    page.off("request", record);
    expect(requests).toEqual([]);
    expect(calls["/uploads"] ?? 0).toBe(0);
  });

  await test.step("upload: a failed upload keeps the file, and Try again uploads it", async () => {
    await picker.setInputFiles({ name: "mri-magnet.md", mimeType: "text/markdown", buffer: Buffer.alloc(12 * 1024, 65) });
    await expect(fileError).toHaveCount(0);
    answers.s3 = (route) => route.fulfill({ status: 403, headers: { "access-control-allow-origin": "*" }, body: "denied" });
    await generate.click();
    const alert = page.getByRole("alert");
    await expect(alert).toContainText("The document could not be uploaded.");
    await expect(alert).toContainText("Check the connection and try again. Your file is still selected.");
    await expect(page.getByText("mri-magnet.md")).toBeVisible();
    await expect(page.getByRole("button", { name: "Try again" })).toBeFocused();
    await expect(page.getByText("Status, in order:")).toBeVisible();
    await shot(page, "upload-failed");
    expect(calls["/generations"] ?? 0).toBe(0);

    answers.s3 = (route) => route.fulfill({ status: 204, headers: { "access-control-allow-origin": "*" } });
    answers["/generations"] = json({ message: "Internal Server Error" }, 500);
    await page.getByRole("button", { name: "Try again" }).click();
    await expect(alert).toContainText("The generation could not start.");
    await expect(alert).toContainText("Your document was uploaded. Try again.");
    await expect(page.getByText("Internal Server Error")).toHaveCount(0);
    await shot(page, "upload-start-failed");
    expect(calls["/uploads"]).toBe(2);
  });

  await test.step("upload: the daily limit points to the videos", async () => {
    answers["/generations"] = json({ message: "The daily limit of generations was reached. Try again tomorrow." }, 429);
    await page.getByRole("button", { name: "Try again" }).click();
    const alert = page.getByRole("alert");
    await expect(alert).toContainText("Today's limit of 5 generations was reached.");
    await expect(alert).toContainText("Try again tomorrow, or watch the videos already made.");
    await expect(page.getByRole("link", { name: "Go to your videos" })).toHaveAttribute("href", "#/");
    await expect(generate).toBeDisabled();
    // Try again started the generation again without a second upload.
    expect(calls["/uploads"]).toBe(2);
    await shot(page, "upload-daily-limit");
  });

  await test.step("player: loading keeps the way back", async () => {
    const slow = held(json(DETAILS));
    answers[`/videos/${id("d")}-1`] = slow.handler;
    await page.evaluate((video) => (window.location.hash = `#/videos/${video}`), `${id("d")}-1`);
    await expect(page.getByRole("status")).toHaveText("Loading the video");
    await expect(page.getByRole("link", { name: "All videos" })).toBeVisible();
    await shot(page, "player-loading");
    slow.release();
  });

  await test.step("player: an unknown or unfinished video is not available", async () => {
    answers[`/videos/${id("e")}-1`] = json({ message: "There is no such video." }, 404);
    await page.evaluate((video) => (window.location.hash = `#/videos/${video}`), `${id("e")}-1`);
    await expect(page.getByRole("alert")).toContainText("This video is not available");
    await expect(page.getByRole("alert")).toContainText("It may still be in production, or the link is wrong.");
    await expect(page.getByRole("link", { name: "Back to all videos" })).toHaveAttribute("href", "#/");
    await expect(page.getByText("There is no such video.")).toHaveCount(0);
    await shot(page, "player-not-available");
  });

  await test.step("player: a video file that fails offers to reload it, which asks for a fresh link", async () => {
    const clip = testInfo.outputPath("clip.mp4");
    execFileSync("ffmpeg", [
      "-nostdin", "-v", "error", "-y",
      "-f", "lavfi", "-i", "color=c=navy:s=640x360:r=24:d=3",
      "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
      "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac",
      "-movflags", "+faststart", clip,
    ]);
    await page.route(VIDEO_URL, (route) => route.fulfill({ status: 403, body: "expired" }));
    await page.route(FRESH_VIDEO_URL, (route) => route.fulfill({ path: clip, contentType: "video/mp4" }));
    const path = `/videos/${VIDEOS[0].video_id}`;
    answers[path] = json(DETAILS);
    await page.evaluate((video) => (window.location.hash = `#/videos/${video}`), VIDEOS[0].video_id);
    const alert = page.getByRole("alert");
    await expect(alert).toContainText("The video could not play.");
    await expect(alert).toContainText("Its link may have expired.");
    await expect(page.getByText(DETAILS.transcript.slice(0, 40))).toBeVisible();
    await shot(page, "player-video-failed");

    const before = calls[path];
    answers[path] = json({ ...DETAILS, video_url: FRESH_VIDEO_URL });
    await page.getByRole("button", { name: "Reload the video" }).click();
    await expect.poll(() => calls[path]).toBe(before + 1);
    await expect(page.locator("video")).toHaveAttribute("src", FRESH_VIDEO_URL);
    await expect(alert).toHaveCount(0);
  });

  await test.step("player: details that cannot load offer Try again", async () => {
    answers[`/videos/${id("f")}-1`] = json({ message: "Internal Server Error" }, 500);
    await page.evaluate((video) => (window.location.hash = `#/videos/${video}`), `${id("f")}-1`);
    await expect(page.getByRole("alert")).toContainText("The video could not be loaded.");
    await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
    await shot(page, "player-load-failed");
  });

  const openGeneration = async (letter: string, status: unknown) => {
    answers[`/generations/${id(letter)}`] = json(status);
    await page.evaluate((generation) => (window.location.hash = `#/generations/${generation}`), id(letter));
  };
  const noErrorNames = async () => {
    const html = await page.content();
    for (const name of ["States.", "TaskFailed", "SpendLimitExceeded", "DocumentRejected"]) expect(html).not.toContain(name);
  };

  await test.step("progress: a rejected document says why and what to upload instead", async () => {
    await openGeneration(
      "1",
      stoppedRun("DocumentRejected", ["failed", "pending", "pending", "pending", "pending", "pending", "pending"], {
        message: "The PDF has no text layer. Scanned documents are not supported.",
      }),
    );
    await expect(page.getByRole("heading", { name: "We could not read this document" })).toBeVisible();
    const alert = page.getByRole("alert");
    await expect(alert).toContainText("The PDF has no text layer. Scanned documents are not supported.");
    await expect(alert).toContainText("Upload a PDF with selectable text, or a TXT or MD file.");
    await expect(page.getByRole("link", { name: "Upload another document" })).toHaveAttribute("href", "#/new");
    await expect(page.getByRole("list", { name: "Steps" }).getByRole("listitem").first()).toContainText("Failed");
    await expect(page.getByText("Elapsed 2:27")).toBeVisible();
    await noErrorNames();
    await shot(page, "progress-document-rejected");
  });

  await test.step("progress: a failed step names it in plain words, with no error names and no bar on the stopped video", async () => {
    await openGeneration("2", RENDER_FAILED);
    await expect(page.getByRole("heading", { name: "Generation stopped" })).toBeVisible();
    const alert = page.getByRole("alert");
    await expect(alert).toContainText("The video could not be rendered, so the generation stopped.");
    await expect(alert).toContainText("Videos that finished are still available.");
    await expect(page.getByRole("link", { name: "Upload the document again" })).toHaveAttribute("href", "#/new");
    await expect(page.getByRole("link", { name: "Go to your videos" })).toHaveAttribute("href", "#/");
    await expect(page.getByRole("list", { name: "Steps" }).getByRole("listitem").nth(5)).toHaveText(/Rendering the video\s*Failed$/);
    const videos = page.getByRole("list", { name: "Videos" }).getByRole("listitem");
    await expect(videos.nth(0)).toContainText("100% · Ready");
    await expect(page.getByRole("link", { name: `Watch ${VIDEO_1}` })).toBeVisible();
    await expect(videos.nth(1)).toContainText("Stopped");
    await expect(videos.nth(1).getByRole("progressbar")).toHaveCount(0);
    await expect(page.getByRole("progressbar", { name: "Estimated progress" })).toHaveCount(0);
    await noErrorNames();
    await shot(page, "progress-step-failed");
  });

  await test.step("progress: a generation that timed out says it took too long", async () => {
    await openGeneration("3", { ...stoppedRun("States.Timeout", ["done", "done", "done", "running", "pending", "pending", "pending"]), status: "TIMED_OUT" });
    await expect(page.getByRole("alert")).toContainText("The generation took too long, so it was stopped.");
    await expect(page.getByRole("alert")).toContainText("Videos that finished are still available.");
    await noErrorNames();
    await shot(page, "progress-timed-out");
  });

  await test.step("progress: the spend limit says no new videos can be made", async () => {
    await openGeneration("4", stoppedRun("SpendLimitExceeded", ["done", "done", "failed", "pending", "pending", "pending", "pending"]));
    await expect(page.getByRole("heading", { name: "Generation stopped" })).toBeVisible();
    await expect(page.getByRole("alert")).toContainText("The spend limit for this demo was reached, so the generation stopped.");
    await expect(page.getByRole("alert")).toContainText(
      "No new videos can be made until the limit is raised. Videos already made still play.",
    );
    await expect(page.getByRole("link", { name: "Go to your videos" })).toHaveAttribute("href", "#/");
    await noErrorNames();
    await shot(page, "progress-spend-limit");
  });

  const nextPoll = async (path: string) => {
    const before = calls[path] ?? 0;
    await page.clock.runFor(2_000);
    await expect.poll(() => calls[path] ?? 0).toBeGreaterThan(before);
  };

  await test.step("progress: a generation that is not found offers a way out", async () => {
    await page.clock.pauseAt(T0 + 147_000);
    answers[`/generations/${id("5")}`] = json({ message: "There is no such generation." }, 404);
    await page.evaluate((generation) => (window.location.hash = `#/generations/${generation}`), id("5"));
    // Five polls 2 seconds apart, because a new generation can briefly read as missing.
    for (let poll = 0; poll < 5; poll += 1) {
      if (await page.getByRole("heading", { name: "This generation was not found" }).isVisible()) break;
      await nextPoll(`/generations/${id("5")}`);
    }
    await expect(page.getByRole("heading", { name: "This generation was not found" })).toBeVisible();
    await expect(page.getByText("The link may be wrong, or it is from an earlier day.")).toBeVisible();
    await expect(page.getByRole("link", { name: "Go to your videos" })).toHaveAttribute("href", "#/");
    await shot(page, "progress-not-found");
  });

  await test.step("progress: a lost connection keeps the last known percent, and recovers on its own or with Try again", async () => {
    const path = `/generations/${id("6")}`;
    await openGeneration("6", RUNNING);
    await expect(page.getByRole("heading", { name: "About 44%" })).toBeVisible();
    answers[path] = (route) => route.abort("internetdisconnected");
    for (let poll = 0; poll < 3; poll += 1) await nextPoll(path);
    const alert = page.getByRole("alert");
    await expect(alert).toContainText("Lost contact with the server. The generation may still be running.");
    await expect(alert).toContainText("Progress shows again when the connection is back.");
    await expect(page.getByRole("heading", { name: "About 44%" })).toBeVisible();
    await expect(page.getByText("Last known")).toBeVisible();
    await shot(page, "progress-connection-lost");

    answers[path] = json(RUNNING);
    await nextPoll(path);
    await expect(alert).toHaveCount(0);
    await expect(page.getByText("Last known")).toHaveCount(0);

    answers[path] = (route) => route.abort("internetdisconnected");
    for (let poll = 0; poll < 3; poll += 1) await nextPoll(path);
    await expect(alert).toContainText("Lost contact with the server.");
    answers[path] = json(RUNNING);
    await page.getByRole("button", { name: "Try again" }).click();
    await expect(alert).toHaveCount(0);
    await expect(page.getByText("Last known")).toHaveCount(0);
  });

  await test.step("access code: a code that stops working says the session ended", async () => {
    answers[`/videos/${id("7")}-1`] = json({ message: "The access code is wrong." }, 401);
    await page.evaluate((video) => (window.location.hash = `#/videos/${video}`), `${id("7")}-1`);
    await expect(page.getByRole("alert")).toHaveText(
      "Your session ended because the access code changed. Enter the current code to continue.",
    );
    await expect(code).toBeVisible();
    await expect(code).toHaveValue("");
    await shot(page, "access-code-session-ended");
    answers[`/videos/${id("7")}-1`] = json(DETAILS);
    await code.fill(CODE);
    await enter.click();
    await expect(page.getByRole("heading", { name: VIDEO_1 })).toBeVisible();
  });
});
