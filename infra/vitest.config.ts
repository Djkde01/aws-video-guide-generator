import { configDefaults, defineConfig } from "vitest/config";

export default defineConfig({
  // Each synthesis fingerprints the pipeline image once per function.
  // cdk.out holds staged image assets, whose files are not this package's tests.
  test: { testTimeout: 60_000, exclude: [...configDefaults.exclude, "cdk.out/**"] },
});
