import { expect, test } from "@playwright/test";

test("AC-toolchain-runs: the app shell loads in a browser", async ({ page }) => {
  await test.step("open the home page", async () => {
    await page.goto("/");
  });
  await test.step("see the product name", async () => {
    await expect(page.getByRole("heading", { name: "Video Guide" })).toBeVisible();
  });
});
