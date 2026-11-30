import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";

// Runs against the deployed stack and generates one real video, so it spends money. The gate
// selects it by its id; `--all` leaves out every test tagged @aws.
const CODE = process.env.E2E_ACCESS_CODE ?? "";
const DOCUMENT = fileURLToPath(new URL("../../samples/way-of-working.md", import.meta.url));
// With the Remotion render on Lambda, a 4-minute video took 14:54 end to end on 2026-11-18,
// and a render that misses Chrome's cold-start launch can add a retry.
const GENERATION_TIMEOUT = 25 * 60_000;
// The first calls after a deploy start the API's container image cold, which took over 6 seconds.
const API_TIMEOUT = 30_000;

// A trace records typed values and request headers in plain text, and this one holds the real
// access code. The video masks it, because the field is a password field.
test.use({ trace: "off" });

test("AC-web-real-flow: on the deployed site a wrong code is rejected, and the right code takes a document to a playing video @aws", async ({ page }) => {
  test.setTimeout(GENERATION_TIMEOUT + 3 * 60_000);
  expect(process.env.E2E_BASE_URL ?? "", "E2E_BASE_URL must name the deployed site").toMatch(/^https:\/\//);
  expect(CODE, "E2E_ACCESS_CODE must hold the deployed access code").not.toBe("");

  await test.step("a wrong code is rejected, with no way to upload", async () => {
    await page.goto("/#/new");
    expect(page.url().startsWith(process.env.E2E_BASE_URL ?? "")).toBe(true);
    await page.getByLabel("Access code").fill(`${CODE}-wrong`);
    await page.getByRole("button", { name: "Enter" }).click();
    await expect(page.getByRole("alert")).toContainText("That code did not work.", { timeout: API_TIMEOUT });
    await expect(page.getByLabel("Document")).toHaveCount(0);
  });

  await test.step("the right code uploads the document and starts the generation", async () => {
    await page.getByLabel("Access code").fill(CODE);
    await page.getByRole("button", { name: "Enter" }).click();
    await page.getByLabel("Document").setInputFiles(DOCUMENT, { timeout: API_TIMEOUT });
    await page.getByRole("button", { name: "Generate videos" }).click();
    await expect(page.getByRole("heading", { name: "Generating videos" })).toBeVisible({ timeout: API_TIMEOUT });
  });

  await test.step("progress reaches done, with a link to the video", async () => {
    // A generation that stops fails here at once, with its reason, instead of timing out.
    const ended = page.getByRole("heading", { name: /^(Done|Generation stopped)$/ });
    await expect(ended).toBeVisible({ timeout: GENERATION_TIMEOUT });
    const reason = (await page.getByRole("alert").allInnerTexts()).join(" ");
    expect(await ended.innerText(), `the generation stopped: ${reason}`).toBe("Done");
    await page.locator('a[href^="#/videos/"]').first().click();
  });

  await test.step("the video plays, with its transcript and real cost", async () => {
    const video = page.locator("video");
    await expect(video).toHaveAttribute("controls");
    await video.evaluate((element: HTMLVideoElement) => {
      element.muted = true;
      return element.play();
    });
    await expect.poll(() => video.evaluate((element: HTMLVideoElement) => element.currentTime)).toBeGreaterThan(0.5);
    const transcript = page.locator('.transcript[lang="es"]');
    await expect.poll(async () => (await transcript.innerText()).split(/\s+/).length).toBeGreaterThan(50);
    const cost = page.getByText(/^\d+\.\d{2} USD$/);
    await expect(cost).toBeVisible();
    expect(Number.parseFloat(await cost.innerText())).toBeGreaterThan(0);
  });
});
