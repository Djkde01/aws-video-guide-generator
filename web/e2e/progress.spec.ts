import { expect, type Page, test } from "@playwright/test";

const CODE = "the-access-code";
const FINISHING = "a".repeat(32);
const FAILING = "b".repeat(32);
const T0 = Date.parse("2026-11-28T10:00:00Z");
const at = (seconds: number) => new Date(T0 + seconds * 1000).toISOString();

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
const MESSAGES: Record<string, string> = { done: "Done", pending: "Waiting" };

/** The run's seven steps as the status reports them, with the states given in order. */
function steps(states: State[], extra: Record<string, object> = {}, failure = "") {
  return LABELS.map(([step, label], index) => ({
    step,
    label,
    state: states[index],
    message: MESSAGES[states[index]] ?? (states[index] === "running" ? label : `${label} failed (${failure})`),
    ...extra[step],
  }));
}

const summary = (id: string, position: number, title: string) => ({
  video_id: `${id}-${position}`,
  title,
  position,
  total: 2,
  document_id: id,
  document_name: "mri-magnet.md",
  duration_seconds: 215,
  cost_usd: "0.16",
  created_at: at(500),
});

const VIDEO_1 = "Cómo funciona el imán de una resonancia";
const VIDEO_2 = "Por qué el helio debe estar tan frío";
const PLAN_SCORE = { plan: { evaluator: { passed: true, score: { met: 3, total: 4 } } } };

const planning = {
  status: "RUNNING",
  step: "Plan",
  videos_total: null,
  videos: [],
  started_at: at(-137),
  progress: {
    percent: 3,
    step: "plan",
    message: "Planning the series",
    steps: steps(["done", "running", "pending", "pending", "pending", "pending", "pending"]),
    videos: [],
  },
};

const twoVideos = {
  ...planning,
  step: "Narrate",
  progress: {
    percent: 44,
    step: "narrate",
    message: "Recording the narration, video 2 of 2",
    steps: steps(["done", "done", "done", "running", "pending", "pending", "pending"], PLAN_SCORE),
    videos: [
      {
        video_id: `${FINISHING}-1`,
        title: VIDEO_1,
        position: 1,
        percent: 70,
        step: "render",
        message: "Rendering the video, 2 of 4 chunks done",
        steps: [{ step: "script", label: "Writing the script", state: "done", message: "Done", evaluator: { passed: true, score: { met: 2, total: 4 } } }],
      },
      {
        video_id: `${FINISHING}-2`,
        title: VIDEO_2,
        position: 2,
        percent: 38,
        step: "narrate",
        message: "Recording the narration",
        // The score is null until the evaluator records one.
        steps: [{ step: "script", label: "Writing the script", state: "done", message: "Done", evaluator: { passed: true, score: null } }],
      },
    ],
  },
};

const allDone = (videoState: Partial<(typeof twoVideos.progress.videos)[number]>) => ({
  ...twoVideos.progress,
  percent: 100,
  step: null,
  message: "The 2 videos are ready",
  steps: steps(["done", "done", "done", "done", "done", "done", "done"], PLAN_SCORE),
  videos: twoVideos.progress.videos.map((video) => ({ ...video, percent: 100, step: null, message: "Ready", ...videoState })),
});

const failingRun = {
  status: "RUNNING",
  step: "Render",
  videos_total: null,
  videos: [],
  started_at: at(-50),
  progress: {
    percent: 60,
    step: "render",
    message: "Rendering the video, 1 of 4 chunks done",
    steps: steps(["done", "done", "done", "done", "done", "running", "pending"]),
    videos: [],
  },
};

const failed = {
  status: "FAILED",
  error: "States.TaskFailed",
  videos_total: null,
  videos: [],
  started_at: at(-50),
  stopped_at: at(11),
  progress: {
    percent: null,
    step: "render",
    message: "Rendering the video failed (States.TaskFailed)",
    steps: steps(["done", "done", "done", "done", "done", "failed", "pending"], {}, "States.TaskFailed"),
    videos: [],
  },
};

async function fakeStatus(page: Page) {
  const backend = { statuses: {} as Record<string, unknown>, calls: {} as Record<string, number> };
  await page.route("**/videos", (route) => route.fulfill({ json: { videos: [] } }));
  for (const id of [FINISHING, FAILING]) {
    backend.calls[id] = 0;
    await page.route(`**/generations/${id}`, (route) => {
      backend.calls[id] += 1;
      return route.fulfill({ json: backend.statuses[id] });
    });
  }
  return backend;
}

/** Lets the page poll once more, two seconds on. */
async function nextPoll(page: Page, backend: Awaited<ReturnType<typeof fakeStatus>>, id: string) {
  const before = backend.calls[id];
  await page.clock.runFor(2_000);
  await expect.poll(() => backend.calls[id]).toBeGreaterThan(before);
}

test("AC-progress-page: the progress page shows the step, message and estimated percent, and ends on the finished videos or the failed step", async ({ page }) => {
  const backend = await fakeStatus(page);
  backend.statuses[FINISHING] = planning;
  backend.statuses[FAILING] = failingRun;
  await page.clock.install({ time: T0 });
  const steps = page.getByRole("list", { name: "Steps" });
  const videos = page.getByRole("list", { name: "Videos" });
  const bar = page.getByRole("progressbar", { name: "Estimated progress" });

  await test.step("open a running generation, and see its step, message, percent and elapsed time", async () => {
    await page.goto(`/#/generations/${FINISHING}`);
    await page.clock.pauseAt(T0 + 10_000);
    await page.getByLabel("Access code").fill(CODE);
    await page.getByRole("button", { name: "Enter" }).click();
    await expect(page.getByRole("heading", { name: "About 3%" })).toBeVisible();
    await expect(page.getByText("estimated", { exact: true })).toBeVisible();
    await expect(bar).toHaveAttribute("aria-valuenow", "3");
    await expect(page.getByRole("status")).toHaveText("Planning the series");
    await expect(page.getByText("Elapsed 2:27")).toBeVisible();
    await expect(steps.getByRole("listitem").nth(0)).toContainText("Reading the document");
    await expect(steps.getByRole("listitem").nth(0)).toContainText("Done");
    await expect(steps.getByRole("listitem").nth(1)).toContainText("Running");
    await expect(steps.getByRole("listitem").nth(6)).toContainText("Pending");
  });

  await test.step("two seconds later, see both videos with their own percent, step and score", async () => {
    backend.statuses[FINISHING] = twoVideos;
    await nextPoll(page, backend, FINISHING);
    await expect(page.getByRole("heading", { name: "About 44%" })).toBeVisible();
    await expect(bar).toHaveAttribute("aria-valuenow", "44");
    await expect(page.getByRole("status")).toHaveText("Recording the narration, video 2 of 2");
    await expect(page.getByText("Elapsed 2:29")).toBeVisible();
    await expect(steps.getByRole("listitem").nth(1)).toContainText("Plan 3/4");
    await expect(steps.getByRole("listitem").nth(3)).toContainText("Running");
    await expect(videos.getByRole("listitem")).toHaveCount(2);
    await expect(videos.getByRole("listitem").nth(0)).toContainText("Video 1 of 2");
    await expect(videos.getByRole("listitem").nth(0)).toContainText("70% · Rendering the video, 2 of 4 chunks done");
    await expect(videos.getByRole("listitem").nth(0)).toContainText("Script 2/4");
    await expect(videos.getByRole("listitem").nth(1)).toContainText("38% · Recording the narration");
    await expect(videos.getByRole("listitem").nth(1)).not.toContainText("Script");
    await expect(page.getByRole("link", { name: /Watch/ })).toHaveCount(0);
  });

  await test.step("a poll without progress keeps the last one on screen", async () => {
    backend.statuses[FINISHING] = { ...twoVideos, progress: null };
    await nextPoll(page, backend, FINISHING);
    await expect(page.getByRole("heading", { name: "About 44%" })).toBeVisible();
    await expect(videos.getByRole("listitem")).toHaveCount(2);
  });

  await test.step("100 percent while the status still runs is not done yet", async () => {
    backend.statuses[FINISHING] = { ...twoVideos, progress: allDone({}) };
    await nextPoll(page, backend, FINISHING);
    await expect(page.getByRole("heading", { name: "About 100%" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Done" })).toHaveCount(0);
    await nextPoll(page, backend, FINISHING);
  });

  await test.step("end on the finished videos, each with a Watch link, and stop polling", async () => {
    backend.statuses[FINISHING] = {
      ...twoVideos,
      status: "SUCCEEDED",
      step: undefined,
      stopped_at: at(23),
      videos_total: 2,
      videos: [summary(FINISHING, 1, VIDEO_1), summary(FINISHING, 2, VIDEO_2)],
      progress: allDone({}),
    };
    await page.clock.runFor(2_000);
    await expect(page.getByRole("heading", { name: "Done" })).toBeVisible();
    await expect(page.getByRole("status")).toHaveText("The 2 videos are ready");
    await expect(page.getByText("Elapsed 2:40")).toBeVisible();
    await expect(videos.getByRole("listitem").nth(1)).toContainText("100% · Ready");
    await expect(page.getByRole("link", { name: `Watch ${VIDEO_2}` })).toHaveAttribute("href", `#/videos/${FINISHING}-2`);
    const finished = backend.calls[FINISHING];
    await page.clock.runFor(30_000);
    expect(backend.calls[FINISHING]).toBe(finished);
    await expect(page.getByText("Elapsed 2:40")).toBeVisible();
  });

  await test.step("open a generation that fails while rendering", async () => {
    await page.evaluate((id) => (window.location.hash = `#/generations/${id}`), FAILING);
    await expect(page.getByRole("heading", { name: "About 60%" })).toBeVisible();
    await expect(page.getByRole("status")).toHaveText("Rendering the video, 1 of 4 chunks done");
  });

  await test.step("end on the failed step and its error, with no percent or bar, and stop polling", async () => {
    backend.statuses[FAILING] = failed;
    await nextPoll(page, backend, FAILING);
    await expect(page.getByRole("heading", { name: "Generation stopped" })).toBeVisible();
    await expect(page.getByRole("alert")).toContainText("The video could not be rendered, so the generation stopped.");
    await expect(steps.getByRole("listitem").nth(5)).toContainText("Failed");
    await expect(steps.getByRole("listitem").nth(5)).not.toContainText("States.");
    await expect(page.getByRole("progressbar")).toHaveCount(0);
    await expect(page.getByText(/About \d+%/)).toHaveCount(0);
    await expect(page.getByText("Elapsed 1:01")).toBeVisible();
    const stopped = backend.calls[FAILING];
    await page.clock.runFor(30_000);
    expect(backend.calls[FAILING]).toBe(stopped);
    await expect(page.getByText("Elapsed 1:01")).toBeVisible();
  });
});
