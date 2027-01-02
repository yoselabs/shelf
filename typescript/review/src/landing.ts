import type { FeatureView, Landing } from "@shelf/ui-contract/review";
import type { Step, StepState } from "@shelf/ui-kit/Steps";

export interface LandingSaid {
  headline: [string, string];
  steps: Step[];
  note: string | undefined;
  files: string[];
  changed: { said: string; files: string[] } | undefined;
  held: { said: string; files: string[] } | undefined;
  url: string | undefined;
  merge: { title: string; body: string; tip: string } | undefined;
  retry: boolean;
  moving: boolean;
}

const PATH = ["opening", "updating", "checking", "merging"];
const LABELS: Record<string, string> = {
  opening: "PR",
  updating: "Main",
  checking: "Check",
  merging: "Merge",
};
const STOPPED_AT: Record<string, string> = {
  refused: "opening",
  error: "opening",
  conflict: "updating",
  main_moved: "updating",
  check_failed: "checking",
};
const HIDES_CHANGED = ["merged", "off"];
const MOVING = ["opening", "updating", "checking", "merging"];

const plural = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;
const ended = (text: string): string => (/[.!?]$/.test(text.trim()) ? text.trim() : `${text.trim()}.`);

function reached(l: Landing): { at: number; state: StepState } {
  if (l.step === "merged") {
    return { at: PATH.length, state: "done" };
  }
  if (l.step === "ready") {
    return { at: 3, state: "waiting" };
  }
  if (l.step === "stopped") {
    return { at: PATH.indexOf(STOPPED_AT[l.stopped?.why ?? ""] ?? "opening"), state: "failed" };
  }
  return { at: Math.max(PATH.indexOf(l.step), 0), state: "now" };
}

function stateAt(i: number, here: { at: number; state: StepState }): StepState {
  if (i < here.at) {
    return "done";
  }
  return i === here.at ? here.state : "todo";
}

function labelOf(id: string, l: Landing): string {
  const done = l.check?.done ?? 0;
  const total = l.check?.total ?? 0;
  const counted = id === "checking" && l.step === "checking" && total > 0;
  return counted ? `Check ${done}/${total}` : (LABELS[id] ?? id);
}

function stepsOf(l: Landing): Step[] {
  const here = reached(l);
  return PATH.map((id, i) => ({ id, label: labelOf(id, l), state: stateAt(i, here) }));
}

const STOPPED: Record<string, (l: Landing) => string> = {
  conflict: (l) => `Main and this feature change the same lines in ${plural(l.stopped?.files?.length ?? 0, "file", "files")}.`,
  check_failed: (l) => {
    const failed = l.check?.failed ?? [];
    return failed.length > 0 ? `The full check failed: ${failed.slice(0, 5).join(", ")}.` : "The full check failed.";
  },
  main_moved: () => "Main changed while the factory was working.",
  refused: () => "GitHub refused the factory.",
  error: () => "The factory hit an error.",
};

const NEXT: Record<string, string> = { true: "", false: " Send it back for changes, or withdraw." };

function stoppedSaid(l: Landing, retry: boolean): string {
  const said = (STOPPED[l.stopped?.why ?? ""] ?? STOPPED.error)?.(l) ?? "";
  const more = l.stopped?.text ? ` ${ended(l.stopped.text)}` : "";
  return `${said}${more}${NEXT[String(retry)]}`;
}

const OFF: Record<string, string> = {
  no_github: "This project is not connected to GitHub.",
  publish_off: "Publishing is turned off for this project.",
};

function offSaid(l: Landing): string {
  const said = OFF[l.off?.why ?? ""] ?? "The factory cannot merge this feature here.";
  return l.off?.text ? `${said} ${ended(l.off.text)}` : said;
}

const HEADLINES: Record<string, [string, string]> = {
  opening: ["Accepted.", "Opening the pull request."],
  updating: ["Accepted.", "Bringing in the newest main."],
  checking: ["Accepted.", "Running the full check."],
  ready: ["Ready to merge.", ""],
  merging: ["Merging into main.", ""],
  merged: ["In main.", ""],
  stopped: ["Merge stopped.", "Nothing was merged."],
  off: ["Accepted.", "The factory cannot merge here."],
};

const headlineOf = (l: Landing): [string, string] => HEADLINES[l.step] ?? ["Accepted.", "The factory is working on the merge."];

function changedOf(l: Landing): LandingSaid["changed"] {
  const files = l.changed ?? [];
  if (files.length === 0) {
    return undefined;
  }
  const why = l.resolved ? " The factory resolved the conflicts." : "";
  return {
    said: `Bringing in main changed ${plural(files.length, "file", "files")} of this feature.${why} Look before you merge.`,
    files,
  };
}

function heldOf(l: Landing): LandingSaid["held"] {
  const files = l.held ?? [];
  if (files.length === 0 || HIDES_CHANGED.includes(l.step)) {
    return undefined;
  }
  return { said: `Changes the factory's own safety code: ${plural(files.length, "file", "files")}. Look at these before merging.`, files };
}

export const mergeConfirm = (view: FeatureView): string => `merge ${view.id} into main`;

function mergeOf(view: FeatureView, l: Landing, notes: string[]): LandingSaid["merge"] {
  if (l.step !== "ready" || !l.tip || !(view.can ?? []).includes("merge")) {
    return undefined;
  }
  const warn = notes.map((n) => ` ${n}`).join("");
  return {
    title: "Merge this feature into main?",
    body: `${view.title} (${view.id}). The factory merges the pull request into main.${warn} This cannot be undone from this page.`,
    tip: l.tip,
  };
}

function noteOf(l: Landing, retry: boolean): string | undefined {
  if (l.step === "stopped") {
    return stoppedSaid(l, retry);
  }
  return l.step === "off" ? offSaid(l) : undefined;
}

function partsOf(view: FeatureView, l: Landing): LandingSaid {
  const stopped = l.step === "stopped";
  const retry = stopped && (view.can ?? []).includes("retry_landing");
  const changed = HIDES_CHANGED.includes(l.step) ? undefined : changedOf(l);
  const held = heldOf(l);
  return {
    headline: headlineOf(l),
    note: noteOf(l, retry),
    steps: l.step === "off" ? [] : stepsOf(l),
    files: stopped ? (l.stopped?.files ?? []) : [],
    changed,
    url: l.url?.startsWith("https://") ? l.url : undefined,
    held,
    merge: mergeOf(
      view,
      l,
      [changed?.said, held?.said].filter((n) => n !== undefined),
    ),
    retry,
    moving: MOVING.includes(l.step),
  };
}

export function landingSaid(view: FeatureView): LandingSaid | undefined {
  const l = view.landing;
  if (!l) {
    return undefined;
  }
  return view.approved === true || l.step === "merged" ? partsOf(view, l) : undefined;
}
