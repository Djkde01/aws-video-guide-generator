import { expect, test } from "@playwright/test";

test("AC-fixture-pass: a passing test", async ({ page }) => {
  await page.setContent("<h1>ok</h1>");
  await expect(page.locator("h1")).toHaveText("ok");
});

test("AC-fixture-aws: a test that needs AWS stays out of --all", { tag: "@aws" }, async () => {
  throw new Error("--all must not run tests tagged @aws");
});
