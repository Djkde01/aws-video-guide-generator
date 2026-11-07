import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";

// Runs against the deployed stack and generates one real video, so it spends money. The gate
// selects it by its id; `--all` leaves out every test tagged @aws.
const CODE = process.env.E2E_ACCESS_CODE ?? "";
const DOCUMENT = fileURLToPath(new URL("../../samples/way-of-working.md", import.meta.url));
// One 3 to 4 minute video took about 7 minutes end to end in the last runs.
const GENERATION_TIMEOUT = 15 * 60_000;

// A trace records typed values and request headers in plain text, and this one holds the real
// access code. The video masks it, because the field is a password field.
test.use({ trace: "off" });

test("AC-web-real-flow: on the deployed site a wrong code is rejected, and the right code takes a document to a playing video @aws", async ({ page }) => {
  test.setTimeout(GENERATION_TIMEOUT + 3 * 60_000);
  expect(process.env.E2E_BASE_URL ?? "", "E2E_BASE_URL must name the deployed site").toMatch(/^https:\/\//);
  expect(CODE, "E2E_ACCESS_CODE must hold the deployed access code").not.toBe("");

  await test.step("a wrong code is rejected, with no way to upload", async () => {
    await page.goto("/#/new");
    await page.getByLabel("Access code").fill(`${CODE}-wrong`);
    await page.getByRole("button", { name: "Enter" }).click();
    await expect(page.getByRole("alert")).toHaveText("The access code is wrong.");
    await expect(page.getByLabel("Document")).toHaveCount(0);
  });

  await test.step("the right code uploads the document and starts the generation", async () => {
    await page.getByLabel("Access code").fill(CODE);
    await page.getByRole("button", { name: "Enter" }).click();
    await page.getByLabel("Document").setInputFiles(DOCUMENT);
    await page.getByRole("button", { name: "Generate videos" }).click();
    await expect(page.getByRole("heading", { name: "Generating videos" })).toBeVisible();
  });

  await test.step("progress reaches done, with a link to the video", async () => {
    await expect(page.getByRole("heading", { name: "Done" })).toBeVisible({ timeout: GENERATION_TIMEOUT });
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
    await expect(page.getByText(/^\d+\.\d{2} USD$/)).toBeVisible();
  });
});
