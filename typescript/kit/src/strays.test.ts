import { expect, test } from "vitest";

const OLD_SHEETS = [
  "board/src/board.css",
  "briefing/src/briefing.css",
  "capacity/src/capacity.css",
  "compare/src/compare.css",
  "cost/src/cost.css",
  "factory/src/legacy.css",
  "factory/src/theme.css",
  "feature/src/feature.css",
  "floor/src/floor.css",
  "hold/src/hold.css",
  "landing/src/landing.css",
  "review/src/review.css",
  "stages/src/stages.css",
  "status/src/status.css",
  "ticket/src/ticket.css",
  "timeline/src/timeline.css",
  "transcript/src/transcript.css",
];
const OLD_SCREENS = [
  "factory/src/App.tsx",
  "factory/src/Follow.tsx",
  "factory/src/TicketView.tsx",
  "factory/src/connection.tsx",
  "factory/src/features.tsx",
];
const SHEETS = import.meta.glob("../../*/src/**/*.css", { query: "?raw", import: "default", eager: true });
const SCREENS = import.meta.glob("../../*/src/**/*.tsx", { query: "?raw", import: "default", eager: true });
const named = (files: Record<string, string>): [string, string][] =>
  Object.entries(files)
    .map(([path, text]): [string, string] => [path.replace("../../", "").replace(/^\.\//, "kit/src/"), text])
    .filter(([path]) => !path.includes(".test."));
const COLOUR = /#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(|\boklch\(/;
const SIZE = /font-size\s*:(?!\s*var\(--k-size-)/;

test("no stylesheet is added outside the kit: a screen is built from kit parts", () => {
  const sheets = named(SHEETS)
    .map(([path]) => path)
    .filter((f) => !f.startsWith("kit/"));
  expect(sheets.length).toBeGreaterThan(10);
  expect(sheets.filter((f) => !OLD_SHEETS.includes(f))).toEqual([]);
});

test("kit styles take colours and type sizes from tokens only", () => {
  const css = Object.entries(SHEETS)
    .filter(([path]) => path.startsWith("./css/"))
    .map(([, text]) => text)
    .join("\n");
  expect(css.length).toBeGreaterThan(1000);
  const stray = css.split("\n").filter((line) => (COLOUR.test(line) && !line.includes("rgb(0 0 0 /")) || SIZE.test(line));
  expect(stray).toEqual([]);
});

test("a screen sets no colours, sizes or inline styles of its own", () => {
  const stray = named(SCREENS)
    .filter(([f]) => !(f.startsWith("kit/") || OLD_SCREENS.includes(f)))
    .filter(([, text]) => COLOUR.test(text) || /style=\{\{|fontSize|className="(?!k-)[a-z]/.test(text))
    .map(([f]) => f);
  expect(stray).toEqual([]);
});
