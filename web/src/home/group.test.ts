import { expect, it } from "vitest";
import type { VideoSummary } from "../api";
import { groupByDocument } from "./group";

const video = (document_id: string, document_name: string, position: number) =>
  ({ video_id: `${document_id}-${position}`, document_id, document_name, position }) as VideoSummary;

it("groups by document, keeping arrival order and sorting each series", () => {
  const groups = groupByDocument([video("b", "b.md", 1), video("a", "a.md", 2), video("a", "a.md", 1)]);

  expect(groups.map((group) => group.documentName)).toEqual(["b.md", "a.md"]);
  expect(groups[1].videos.map((item) => item.position)).toEqual([1, 2]);
});

it("keeps apart two uploads of a file with the same name", () => {
  expect(groupByDocument([video("a", "same.md", 1), video("b", "same.md", 1)])).toHaveLength(2);
});

it("gives nothing for no videos", () => {
  expect(groupByDocument([])).toEqual([]);
});
