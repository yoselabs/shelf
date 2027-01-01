import type { FeatureView, Merge } from "@shelf/ui-contract/review";

export interface CodeRef {
  title: string;
  merges: string[];
  open?: string | undefined;
  only?: string | undefined;
}

export interface PathRow {
  id: string;
  path: string;
  line: string;
  aside: string;
  code: CodeRef;
}

const OTHER = "integration";
const num = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;

export const mergeKey = (m: Merge): string => `${m.merge_sha}:${m.task}`;

export function taskTitle(view: FeatureView, key: string): string {
  if (key === OTHER) {
    return "Fixes made while merging";
  }
  const title = view.tasks.find((t) => t.key === key)?.title ?? key;
  return title.startsWith("Review comment") ? "Work on a comment you sent back" : title;
}

export function kept(view: FeatureView): Merge[] {
  const own = view.merges.filter((m) => m.task !== OTHER);
  return own.filter((m, i) => !own.slice(i + 1).some((later) => later.task === m.task));
}

export const isTest = (path: string): boolean =>
  /(^|\/)tests?\//.test(path) || /(^|\/)test_[^/]*$/.test(path) || /\.test\.[a-z]+$/.test(path);

export const linesSaid = (adds: number, dels: number): string =>
  `${num(adds, "line", "lines")} added, ${dels === 0 ? "none" : dels} removed`;

interface Touch {
  path: string;
  adds: number;
  dels: number;
  merges: Merge[];
}

function touches(view: FeatureView): Touch[] {
  const by = new Map<string, Touch>();
  for (const m of kept(view)) {
    for (const f of m.files) {
      const was = by.get(f.path) ?? { path: f.path, adds: 0, dels: 0, merges: [] };
      by.set(f.path, { path: f.path, adds: was.adds + f.adds, dels: was.dels + f.dels, merges: [...was.merges, m] });
    }
  }
  return [...by.values()];
}

const codeAt = (t: Touch): CodeRef => ({ title: t.path, merges: t.merges.map(mergeKey), open: t.path, only: t.path });
const sizeOf = (t: { adds: number; dels: number }): number => t.adds + t.dels;

function testsSaid(tests: number, all: number): string {
  if (tests === 0) {
    return "None of them is a test.";
  }
  const many = tests === all ? "All" : String(tests);
  return `${many} of them ${tests === 1 ? "is a test" : "are tests"}.`;
}

export function changesNote(view: FeatureView): string {
  const all = touches(view);
  if (all.length === 0) {
    return "";
  }
  const adds = all.reduce((n, t) => n + t.adds, 0);
  const dels = all.reduce((n, t) => n + t.dels, 0);
  const tests = all.filter((t) => isTest(t.path)).length;
  const who = num(kept(view).length, "subtask", "subtasks");
  return `${who} changed ${num(all.length, "file", "files")}: ${linesSaid(adds, dels)}. ${testsSaid(tests, all.length)}`;
}

export function otherSaid(view: FeatureView): string | null {
  const n = view.merges.filter((m) => m.task === OTHER).length;
  if (n === 0) {
    return null;
  }
  const what = num(n, "more merge is", "more merges are");
  return `${what} not a subtask: repairs the factory made and work merged in from main. They are not listed here.`;
}

export function repairsSaid(m: Merge): string | null {
  const n = m.repairs ?? 0;
  return n === 0 ? null : `${num(n, "merge conflict was", "merge conflicts were")} fixed by the factory while merging this`;
}

const LARGEST = 3;

export function lookFirst(view: FeatureView): PathRow[] {
  const all = touches(view);
  const shared = all
    .filter((t) => t.merges.length > 1)
    .map(
      (t): PathRow => ({
        id: `shared:${t.path}`,
        path: t.path,
        line: `Changed by ${t.merges.length} subtasks, one after another`,
        aside: linesSaid(t.adds, t.dels),
        code: codeAt(t),
      }),
    );
  const large = all
    .filter((t) => !isTest(t.path) && t.merges.length === 1 && sizeOf(t) > 0)
    .sort((a, b) => sizeOf(b) - sizeOf(a))
    .slice(0, LARGEST)
    .map(
      (t): PathRow => ({
        id: `large:${t.path}`,
        path: t.path,
        line: `One of the largest changes outside tests, in "${taskTitle(view, t.merges[0]?.task ?? "")}"`,
        aside: linesSaid(t.adds, t.dels),
        code: codeAt(t),
      }),
    );
  return [...shared, ...large];
}

export function fileRows(view: FeatureView): PathRow[] {
  return touches(view)
    .sort((a, b) => a.path.localeCompare(b.path))
    .map(
      (t): PathRow => ({
        id: `file:${t.path}`,
        path: t.path,
        line: `${linesSaid(t.adds, t.dels)}${t.merges.length > 1 ? `, by ${t.merges.length} subtasks` : ""}`,
        aside: isTest(t.path) ? "Test" : "",
        code: codeAt(t),
      }),
    );
}
