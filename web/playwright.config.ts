import { defineConfig } from "@playwright/test";

const port = 5173;

export default defineConfig({
  testDir: "e2e",
  outputDir: process.env.DWP_EVIDENCE_DIR ?? "test-results",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? `http://localhost:${port}`,
    video: "on",
    trace: "on",
    screenshot: "on",
  },
  webServer: process.env.E2E_BASE_URL
    ? undefined
    : {
        command: `pnpm exec vite --port ${port} --strictPort`,
        port,
        reuseExistingServer: false,
      },
});
