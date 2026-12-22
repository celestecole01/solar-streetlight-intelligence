import { fmt, markError, titleCase } from "./format";

test("fmt handles null and units", () => {
  expect(fmt(null)).toBe("n/a");
  expect(fmt(12.345, 2, "V")).toBe("12.35 V");
});

test("markError returns the offending line and 1-based column", () => {
  const m = markError("WHEN a\nTHEN b", { line: 2, column: 6, length: 1 });
  expect(m).toEqual({ lineText: "THEN b", column: 6, length: 1, line: 2 });
  expect(markError("x", { line: 5, column: 1, length: 1 })).toBeNull();
});

test("titleCase", () => {
  expect(titleCase("panel_soiling_or_shading")).toBe("Panel Soiling Or Shading");
});
