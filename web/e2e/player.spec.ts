import { execFileSync } from "node:child_process";
import { expect, type Page, test } from "@playwright/test";

const CODE = "the-access-code";
const VIDEO_ID = `${"a".repeat(32)}-1`;
const VIDEO_URL = "https://s3.test/video.mp4?X-Amz-Expires=3600";
const TRANSCRIPT = "Una vez, un equipo decidió escribir primero sus pruebas.";
const DETAILS = {
  video_id: VIDEO_ID,
  title: "Pruebas primero",
  position: 1,
  total: 2,
  document_id: "a".repeat(32),
  document_name: "guide.md",
  duration_seconds: 312,
  cost_usd: "0.8125",
  created_at: "2026-11-04T10:00:00+00:00",
  transcript: TRANSCRIPT,
  video_url: VIDEO_URL,
  url_expires_in: 3600,
};

async function open(page: Page) {
  await page.route("**/videos", (route) => route.fulfill({ json: { videos: [] } }));
  await page.goto(`/#/videos/${VIDEO_ID}`);
  await page.getByLabel("Access code").fill(CODE);
  await page.getByRole("button", { name: "Enter" }).click();
}

test("AC-web-player: a finished video plays, with its transcript below and its real cost", async ({ page }, testInfo) => {
  // The same encoding the pipeline renders, built here so that no video enters the repository.
  const clip = testInfo.outputPath("clip.mp4");
  execFileSync("ffmpeg", [
    "-nostdin", "-v", "error", "-y",
    "-f", "lavfi", "-i", "color=c=navy:s=640x360:r=24:d=3",
    "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac",
    "-movflags", "+faststart", clip,
  ]);
  await page.route(`**/videos/${VIDEO_ID}`, (route) =>
    route.request().headers()["x-access-code"] === CODE
      ? route.fulfill({ json: DETAILS })
      : route.fulfill({ status: 401, json: {} }),
  );
  await page.route(VIDEO_URL, (route) => route.fulfill({ path: clip, contentType: "video/mp4" }));

  await test.step("open the video", async () => {
    await open(page);
    await expect(page.getByRole("heading", { name: "Pruebas primero" })).toBeVisible();
  });

  await test.step("see its real cost and details", async () => {
    await expect(page.getByText("0.81 USD")).toBeVisible();
    await expect(page.getByText("Part 1 of 2")).toBeVisible();
    await expect(page.getByText("5:12")).toBeVisible();
    await expect(page.getByText("guide.md")).toBeVisible();
  });

  const video = page.locator("video");
  await test.step("play it, and see time advance", async () => {
    await expect(video).toHaveAttribute("controls");
    await video.evaluate((element: HTMLVideoElement) => {
      element.muted = true;
      return element.play();
    });
    await expect.poll(() => video.evaluate((element: HTMLVideoElement) => element.currentTime)).toBeGreaterThan(0.5);
  });

  await test.step("read the transcript below the video", async () => {
    const transcript = page.getByText(TRANSCRIPT);
    await expect(transcript).toBeVisible();
    const videoBox = (await video.boundingBox())!;
    const transcriptBox = (await transcript.boundingBox())!;
    expect(transcriptBox.y).toBeGreaterThanOrEqual(videoBox.y + videoBox.height);
  });
});

test("an unknown video says it is not available", async ({ page }) => {
  await page.route(`**/videos/${VIDEO_ID}`, (route) =>
    route.fulfill({ status: 404, json: { message: "There is no such video." } }),
  );

  await open(page);

  await expect(page.getByRole("alert")).toContainText("This video is not available");
  await expect(page.locator("video")).toHaveCount(0);
});

test("a video that cannot load, such as an expired link, offers to reload it", async ({ page }) => {
  await page.route(`**/videos/${VIDEO_ID}`, (route) => route.fulfill({ json: DETAILS }));
  await page.route(VIDEO_URL, (route) => route.fulfill({ status: 403, body: "expired" }));

  await open(page);

  await expect(page.getByRole("alert")).toContainText("The video could not play.");
  await expect(page.getByRole("button", { name: "Reload the video" })).toBeVisible();
  await expect(page.getByText(TRANSCRIPT)).toBeVisible();
});

test("a transcript with a long unbroken text fits a phone without scrolling sideways", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  const long = `https://example.test/${"una_ruta_muy_larga_".repeat(8)}`;
  await page.route(`**/videos/${VIDEO_ID}`, (route) =>
    route.fulfill({ json: { ...DETAILS, transcript: long } }),
  );
  await page.route(VIDEO_URL, (route) => route.fulfill({ status: 403, body: "expired" }));

  await open(page);

  await expect(page.getByText(long)).toBeVisible();
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width).toBeLessThanOrEqual(375);
});

test("the transcript is marked as Spanish, and the video has a name", async ({ page }) => {
  await page.route(`**/videos/${VIDEO_ID}`, (route) => route.fulfill({ json: DETAILS }));
  await page.route(VIDEO_URL, (route) => route.fulfill({ status: 403, body: "expired" }));

  await open(page);

  await expect(page.getByText(TRANSCRIPT)).toHaveAttribute("lang", "es");
  await expect(page.locator("video")).toHaveAccessibleName("Pruebas primero");
});
