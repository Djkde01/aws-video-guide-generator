import { defineConfig } from "vitest/config";

export default defineConfig({
  // Each synthesis fingerprints the pipeline image once per function.
  test: { testTimeout: 60_000 },
});
