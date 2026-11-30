import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { fileProblem, MAX_DOCUMENT_BYTES } from "./file-check";

const MB = 1024 * 1024;

describe("fileProblem", () => {
  it("accepts a PDF, TXT or MD file, in any case, up to the limit", () => {
    for (const name of ["guide.pdf", "notes.TXT", "readme.Md"]) expect(fileProblem({ name, size: 10 })).toBe("");
    expect(fileProblem({ name: "guide.pdf", size: MAX_DOCUMENT_BYTES })).toBe("");
  });

  it("refuses any other type", () => {
    for (const name of ["notes.docx", "README", "guide.pdf.exe", "pdf"]) {
      expect(fileProblem({ name, size: 48 * 1024 })).toBe(
        "This file type is not supported. Choose a PDF, TXT or MD file.",
      );
    }
  });

  it("names the size of a file over the limit", () => {
    expect(fileProblem({ name: "annual-report.pdf", size: Math.round(31.2 * MB) })).toBe(
      "This file is 31.2 MB. The limit is 25 MB. Choose a smaller file.",
    );
    expect(fileProblem({ name: "guide.md", size: MAX_DOCUMENT_BYTES + 1 })).toContain("The limit is 25 MB.");
  });

  it("refuses an empty file", () => {
    expect(fileProblem({ name: "guide.md", size: 0 })).toBe("This file is empty. Choose a file with text in it.");
  });

  it("checks the type before the size", () => {
    expect(fileProblem({ name: "notes.docx", size: 0 })).toContain("not supported");
  });
});

describe("MAX_DOCUMENT_BYTES", () => {
  it("is the limit the API enforces", () => {
    const config = readFileSync(new URL("../../../pipeline/src/video_guide/config.py", import.meta.url), "utf8");
    const found = /^MAX_DOCUMENT_BYTES = ([\d_ *]+)$/m.exec(config);
    expect(found, "MAX_DOCUMENT_BYTES in pipeline/src/video_guide/config.py").not.toBeNull();
    const bytes = found![1].split("*").reduce((product, factor) => product * Number(factor.replace(/_/g, "").trim()), 1);
    expect(MAX_DOCUMENT_BYTES).toBe(bytes);
  });
});
