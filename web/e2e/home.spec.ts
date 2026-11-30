import { expect, type Page, test } from "@playwright/test";

const CODE = "the-access-code";

const video = (document: string, name: string, position: number, cost: string, title: string) => ({
  video_id: `${document.repeat(32)}-${position}`,
  title,
  position,
  total: 2,
  document_id: document.repeat(32),
  document_name: name,
  duration_seconds: 300 + position,
  cost_usd: cost,
  created_at: "2026-11-04T10:00:00+00:00",
});

async function open(page: Page, videos: unknown[]) {
  await page.route("**/videos", (route) =>
    route.request().headers()["x-access-code"] === CODE
      ? route.fulfill({ json: { videos } })
      : route.fulfill({ status: 401, json: { message: "The access code is wrong." } }),
  );
  await page.goto("/");
  await page.getByLabel("Access code").fill(CODE);
  await page.getByRole("button", { name: "Enter" }).click();
}

test("AC-web-home-grouped: videos appear grouped under their document, each with its cost", async ({ page }) => {
  await test.step("open the home page with videos of two documents", async () => {
    await open(page, [
      video("b", "otro.pdf", 1, "1.2", "Un solo video"),
      video("a", "guide.md", 2, "0.75", "La segunda parte"),
      video("a", "guide.md", 1, "0.8125", "La primera parte"),
    ]);
    await expect(page.getByRole("heading", { name: "guide.md" })).toBeVisible();
  });

  const group = (name: string) => page.getByRole("region", { name });

  await test.step("see each video under its document, in series order", async () => {
    await expect(group("guide.md").getByRole("listitem")).toHaveCount(2);
    await expect(group("guide.md").getByRole("listitem").first()).toContainText("La primera parte");
    await expect(group("guide.md").getByRole("listitem").last()).toContainText("La segunda parte");
    await expect(group("otro.pdf").getByRole("listitem")).toHaveCount(1);
    await expect(group("otro.pdf")).toContainText("Un solo video");
  });

  await test.step("see the real cost of each", async () => {
    await expect(group("guide.md").getByRole("listitem").first()).toContainText("0.81 USD");
    await expect(group("guide.md").getByRole("listitem").last()).toContainText("0.75 USD");
    await expect(group("otro.pdf").getByRole("listitem")).toContainText("1.20 USD");
  });

  await test.step("follow a video to its player", async () => {
    await expect(page.getByRole("link", { name: "La primera parte" })).toHaveAttribute(
      "href",
      `#/videos/${"a".repeat(32)}-1`,
    );
  });
});

test("with no videos, the home page points to the upload", async ({ page }) => {
  await open(page, []);

  await expect(page.getByText("No videos yet")).toBeVisible();
  await page.getByRole("link", { name: "New videos" }).click();
  await expect(page.getByLabel("Document")).toBeVisible();
});

test("a home page that cannot load says so, in plain words", async ({ page }) => {
  await open(page, []);
  await expect(page.getByText("No videos yet")).toBeVisible();
  await page.route("**/videos", (route) => route.fulfill({ status: 500, json: { message: "It broke." } }));

  await page.reload();

  await expect(page.getByRole("alert")).toContainText("The videos could not be loaded.");
});

test("a long file name fits a phone without scrolling sideways", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });

  await open(page, [video("a", `${"Manual_de_Usuario_".repeat(4)}Final.pdf`, 1, "0.75", "La primera parte")]);

  await expect(page.getByRole("link", { name: "La primera parte" })).toBeVisible();
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width).toBeLessThanOrEqual(375);
});
