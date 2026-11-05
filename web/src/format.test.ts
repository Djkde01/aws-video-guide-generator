import { expect, it } from "vitest";
import { formatCost, formatDuration } from "./format";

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
