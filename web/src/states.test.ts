import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { ApiFailure } from "./api";
import { codeProblem, DAILY_GENERATION_CAP, uploadProblem } from "./states";

describe("codeProblem", () => {
  it("tells a wrong code from an unreachable or failing server", () => {
    expect(codeProblem(401)).toBe("wrong");
    expect(codeProblem(0)).toBe("unreachable");
    // 200 is a success that was not JSON, so not the API.
    for (const status of [200, 429, 500, 503]) expect(codeProblem(status)).toBe("server");
  });
});

describe("uploadProblem", () => {
  it("shows the API's reason when it refuses the file", () => {
    expect(uploadProblem("upload", new ApiFailure(400, "The file must not be empty, and the limit is 25 MB."))).toEqual({
      kind: "file",
      message: "The file must not be empty, and the limit is 25 MB.",
    });
  });

  it("offers to try the upload again when it could not reach the server or S3", () => {
    for (const status of [0, 403, 429, 500, 503]) {
      expect(uploadProblem("upload", new ApiFailure(status, "anything"))).toEqual({ kind: "upload-failed" });
    }
  });

  it("names the daily cap only for the daily cap's 429", () => {
    expect(
      uploadProblem("start", new ApiFailure(429, "The daily limit of generations was reached. Try again tomorrow.")),
    ).toEqual({ kind: "daily-limit" });
    expect(uploadProblem("start", new ApiFailure(429, "Too Many Requests"))).toEqual({ kind: "start-failed" });
  });

  it("offers to try the start again on any other failure", () => {
    for (const status of [0, 400, 404, 409, 500]) {
      expect(uploadProblem("start", new ApiFailure(status, "anything"))).toEqual({ kind: "start-failed" });
    }
  });

  it("shows nothing for a 401, which returns to the code form", () => {
    expect(uploadProblem("upload", new ApiFailure(401, "The access code is wrong."))).toBeNull();
    expect(uploadProblem("start", new ApiFailure(401, "The access code is wrong."))).toBeNull();
  });
});

describe("DAILY_GENERATION_CAP", () => {
  it("is the cap the stack gives the API", () => {
    const stack = readFileSync(new URL("../../infra/lib/video-guide-stack.ts", import.meta.url), "utf8");
    const found = /^const DAILY_GENERATION_CAP = "(\d+)";$/m.exec(stack);
    expect(found, "DAILY_GENERATION_CAP in infra/lib/video-guide-stack.ts").not.toBeNull();
    expect(DAILY_GENERATION_CAP).toBe(Number(found![1]));
  });
});
