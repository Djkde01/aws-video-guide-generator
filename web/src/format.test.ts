import { expect, it } from "vitest";
import { formatCost, formatDuration, formatSize } from "./format";

it("shows cost in dollars and cents", () => {
  expect(formatCost("0.8125")).toBe("0.81 USD");
  expect(formatCost("2")).toBe("2.00 USD");
});

it("shows duration in minutes and seconds", () => {
  expect(formatDuration(312)).toBe("5:12");
  expect(formatDuration(301.5)).toBe("5:02");
  expect(formatDuration(59.6)).toBe("1:00");
  expect(formatDuration(0)).toBe("0:00");
});

it("shows a file size in KB, or MB from 1024 KB", () => {
  expect(formatSize(31)).toBe("1 KB");
  expect(formatSize(12_300)).toBe("12 KB");
  expect(formatSize(2_621_440)).toBe("2.5 MB");
});
