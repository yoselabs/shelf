// @vitest-environment jsdom

import type { FeatureView } from "@shelf/ui-contract/review";
import { stage } from "@shelf/ui-kit/testing";
import { act } from "react";
import { expect, test, vi } from "vitest";
import { Review, type ReviewAct, type ReviewProps } from "./Review";
import { reviewFixture } from "./sample";

const dom = stage();
const ready: FeatureView = { ...reviewFixture, spec: { ...reviewFixture.spec, points: reviewFixture.spec.points.slice(0, 2) } };
const sent = () => Promise.resolve({ ok: true, note: "" });

const show = (view: FeatureView, over: Partial<ReviewProps> = {}) => {
  const onAct = vi.fn((_a: ReviewAct) => sent());
  dom.render(<Review view={view} artifactUrl={(p) => `art/${p}`} onAct={onAct} confirmHoldMs={0} {...over} />);
  return onAct;
};
const labels = () => [...document.body.querySelectorAll("button")].map((b) => b.textContent ?? "");

test("a blocked feature shows no accept button, the work list first, and a picture in each folded proof", () => {
  show(reviewFixture);
  expect(dom.host.querySelector("h1")?.textContent).toBe(
    "You cannot accept this feature yet. The proof of 1 promise is older than the code and 1 promise has no proof.",
  );
  expect(labels().some((l) => l.startsWith("Accept the feature"))).toBe(false);
  expect([...dom.host.querySelectorAll(".k-section-title")].map((h) => h.textContent)).toEqual([
    "Needs your eyes4",
    "What changed3",
    "Where to look first3",
    "What you get2",
    "The code5",
    "About this feature",
  ]);
  const small = dom.host.querySelector<HTMLImageElement>(".k-picture[data-small] img");
  expect(small?.alt).toContain("Run board after");
  expect(small?.getAttribute("src")).toMatch(/^art\/data:image/);
});

test("an unfolded proof shows before beside after, other cases folded, and outputs as text", () => {
  show(reviewFixture);
  dom.press("A run card shows a badge");
  const captions = [...dom.host.querySelectorAll("figcaption")].map((c) => c.textContent ?? "");
  expect(captions[0]).toMatch(/^Before: Run board before/);
  expect(captions[1]).toMatch(/^After: Run board after/);
  expect(dom.host.textContent).toContain("Empty: before and after");
  dom.press("The threshold is a setting");
  expect(dom.host.querySelector(".k-code-block")?.textContent).toBe("cost.badge_ratio = 2.0");
  const img = dom.host.querySelector<HTMLImageElement>(".k-picture:not([data-small]) img");
  act(() => {
    img?.dispatchEvent(new Event("error"));
  });
  expect(dom.host.textContent).toContain("This picture could not be loaded.");
});

test("accepting asks first when risks are open, then shows the receipt and the commands once accepted", async () => {
  const onAct = show(ready);
  dom.press("Accept the feature");
  expect(document.body.textContent).toContain("Accept with 2 open risks?");
  expect(onAct).not.toHaveBeenCalled();
  act(() => [...document.body.querySelectorAll<HTMLElement>("[role=alertdialog] button")].find((b) => b.textContent === "Accept")?.click());
  await dom.settle();
  expect(onAct).toHaveBeenCalledWith({ kind: "accept", unshown: [], confirm: `open a pull request for ${ready.id}` });
  expect(dom.host.querySelector("h1")?.textContent).toBe("Your acceptance is sent. The factory has not confirmed it yet.");
  expect(dom.host.textContent).toContain("Sent to the factory: your acceptance");
  dom.render(null);
  show({ ...ready, approved: true, merge_help: ["read this", "  git push origin a:b", "  gh pr create"] });
  expect(dom.host.querySelector(".k-code-block")?.textContent).toBe("git push origin a:b\ngh pr create");
  dom.render(null);
  const calm = show({ ...ready, findings: [], publish: "on" });
  dom.press("Accept the feature");
  expect(calm).not.toHaveBeenCalled();
  const asked = document.body.querySelector("[role=alertdialog]")?.textContent ?? "";
  expect(asked).toContain("Open a pull request for this feature?");
  expect(asked).toContain(`${ready.title} (${ready.id}).`);
  expect(asked).toContain("opens a pull request on GitHub. Nothing is merged");
  dom.press("Open pull request");
  expect(calm).toHaveBeenCalledWith({ kind: "accept", unshown: [], confirm: `open a pull request for ${ready.id}` });
  expect(dom.host.textContent).toContain("This page cannot tell whether a reviewer looked.");
});

test("a look is confirmed with what was seen, and a comment can be removed before it is sent", async () => {
  const look: FeatureView = {
    ...ready,
    spec: { revision: 1, points: [{ id: "L1", text: "It looks calm.", proof_kind: "look", status: "needs_look", evidence: [] }] },
    evidence: {
      tip: ready.tip,
      items: [
        {
          id: "E",
          acceptance: "L1",
          kind: "look",
          status: "needs_look",
          commit: "c",
          summary: "",
          artifacts: [
            { path: "clip.webm", mime: "video/webm", role: "case", label: "A clip" },
            { path: "x.zip", mime: "application/zip", role: "case" },
          ],
        },
      ],
    },
    findings: [],
    merges: [],
    review: { comments: [{ id: "c", anchor: { layer: 1, ref: "L1" }, type: "fix", text: "older words", at: 10 }], waivers: [] },
  };
  const onAct = show(look, { onBack: vi.fn() });
  expect(dom.host.querySelector("video")?.getAttribute("src")).toBe("art/clip.webm");
  expect(dom.host.textContent).toContain("x.zip: this file cannot be shown here.");
  expect(dom.host.textContent).toContain("No picture from before the change was sent, so this may be new.");
  expect(dom.host.textContent).toContain("Nothing was merged into this feature yet.");
  expect(dom.host.textContent).toContain("1 comment you sent back before");
  dom.press("It is right");
  dom.write("opened it on the phone");
  dom.press("It is right");
  await dom.settle();
  expect(onAct).toHaveBeenCalledWith({ kind: "look", point: "L1", text: "opened it on the phone" });
  dom.press("Comment");
  dom.press("Cancel");
  dom.press("Comment");
  dom.write("too loud");
  dom.press("Keep this comment");
  expect(dom.host.textContent).toContain("About: It looks calm.");
  dom.press("too loud");
  dom.press("Remove");
  expect(dom.host.textContent).not.toContain("too loud");
});

test("code opens over the page from the row that raised doubt, and a part of it can be commented", () => {
  const onAct = show(reviewFixture);
  dom.press("A run that fails early");
  dom.press("Read the code");
  const panel = document.body.querySelector("[role=dialog]");
  expect(panel?.textContent).toContain("src/yosefactory/serve/model.py");
  expect(panel?.querySelectorAll(".k-diff").length).toBeGreaterThan(0);
  dom.press("Comment on this part");
  dom.write("sort by finish time");
  dom.press("Keep this comment");
  expect(dom.host.textContent).toMatch(/About: src\/yosefactory\/serve\/model\.py:\d+/);
  dom.press("Send back with 1 comment");
  dom.press("Send it back");
  const call = onAct.mock.calls[0]?.[0];
  expect(call).toMatchObject({ kind: "send_back", comments: [{ type: "change", text: "sort by finish time", layer: "4" }] });
  dom.press("Compute cost against history");
  expect(dom.host.textContent).toContain("Commits");
});

test("a changed feature offers only the new version, and a feature with a gap says which files", () => {
  const onLoadNew = vi.fn();
  show(reviewFixture, { newestTip: "newer", onLoadNew });
  expect(dom.host.querySelector("[role=alert], .k-banner")?.textContent).toContain("This feature changed since you opened it.");
  expect(dom.host.querySelector("h1")?.textContent).toBe("You are looking at the older version, so nothing can be accepted here.");
  expect(labels()).not.toContain("Comment");
  dom.press("Load the new version");
  expect(onLoadNew).toHaveBeenCalled();
  const first = reviewFixture.merges[0];
  const gap: FeatureView = {
    ...reviewFixture,
    tasks: [...reviewFixture.tasks, { key: "T9", title: "Later", state: "deferred", serves: [] }],
    merges: first ? [{ ...first, files: first.files.map((f) => ({ ...f, adds: f.adds + 3, hunks: undefined })) }] : [],
  };
  dom.render(null);
  show(gap);
  dom.press("Part of the code could not be shown");
  expect(dom.host.textContent).toContain("Compare these files on GitHub before you merge.");
  expect(dom.host.textContent).toContain("Left out of this feature");
  expect(dom.host.textContent).toContain("1 subtask changed 2 files: 16 lines added, 1 removed. 1 of them is a test.");
  dom.press(first?.files[0]?.path ?? "");
  dom.press("Read this file");
  expect(document.body.querySelector("[role=dialog]")?.textContent).toContain("The lines of this file were not sent.");
});

test("accepting with code that was not shown names it, and the page says what became of the pull request", async () => {
  const first = ready.merges[0];
  const cut: FeatureView = {
    ...ready,
    findings: [],
    merges: first ? [{ ...first, files: first.files.map((f) => ({ ...f, adds: f.adds + 3 })) }] : [],
  };
  const onAct = show(cut);
  dom.press("Accept the feature");
  act(() => [...document.body.querySelectorAll<HTMLElement>("[role=alertdialog] button")].find((b) => b.textContent === "Accept")?.click());
  await dom.settle();
  const got = onAct.mock.calls[0]?.[0];
  expect(got?.kind === "accept" ? got.unshown[0] : "").toMatch(/ \(the changed lines were not all sent\)$/);
  dom.render(null);
  show({ ...ready, approved: true, published: {} });
  expect(dom.host.textContent).toContain(
    "The factory is checking the accepted version for secrets, pushing it and opening the pull request.",
  );
  dom.render(null);
  show({ ...ready, approved: true, published: {}, publish: "off", merge_help: ["  git push origin a:b"] });
  expect(dom.host.textContent).not.toContain("The factory is checking");
  expect(dom.host.querySelector(".k-code-block")?.textContent).toBe("git push origin a:b");
  dom.render(null);
  show({ ...ready, approved: true, published: { url: "https://github.com/o/r/pull/1", branch: "feature/x" } });
  expect(dom.host.querySelector("a[href='https://github.com/o/r/pull/1']")?.textContent).toContain("Open the pull request");
  expect(dom.host.textContent).toContain("from feature/x");
  dom.render(null);
  show({ ...ready, approved: true, published: { refused: "a GitHub token was found." } });
  expect(dom.host.textContent).toContain(
    "no pull request was opened: a GitHub token was found. Once the cause is fixed, accept the new version.",
  );
  dom.render(null);
  show({ ...ready, approved: true, published: { error: "origin cannot be reached" } });
  expect(dom.host.textContent).toContain("could not open the pull request: origin cannot be reached. It tries a few times by itself.");
});

test("findings of the AI review are shown worst first with the small ones folded, and the page says how far the review is", () => {
  const reviewed: FeatureView = {
    ...ready,
    findings: [
      { id: "f1", severity: "blocker", what: "<b>Loses data</b> on retry", file: "src/a.py", line: 12 },
      { id: "f2", severity: "minor", what: "A name could be clearer", file: "", line: 0 },
    ],
    reviewState: "done",
    reviewVerdict: "request_changes",
    reviewNote: "One problem must be fixed.",
    reviewUnread: ["data/big.json"],
  };
  show(reviewed);
  const text = dom.host.textContent ?? "";
  expect(text).toContain("<b>Loses data</b> on retry");
  expect(dom.host.querySelector("b")).toBeNull();
  expect(text).toContain("Serious risk");
  expect(text).toContain("An AI reviewer read this version and asks for changes.");
  expect(text).toContain("One problem must be fixed.");
  expect(text).toContain("did not read these files because they are too large: data/big.json");
  expect(labels().some((l) => l.startsWith("Accept the feature"))).toBe(true);
  dom.render(null);
  show({ ...ready, findings: [], reviewState: "running" });
  expect(dom.host.textContent).toContain("An AI reviewer is reading this version.");
  expect(dom.host.textContent).not.toContain("cannot tell whether a reviewer looked");
  dom.render(null);
  show({ ...ready, findings: [], reviewState: "unavailable", reviewNote: "no quota" });
  expect(dom.host.textContent).toContain("The AI review could not run");
  expect(dom.host.textContent).toContain("no quota");
  dom.render(null);
  show({ ...ready, findings: [], reviewState: "done", reviewVerdict: "approve" });
  expect(dom.host.textContent).toContain("found nothing that should stop it");
});

test("old problems the feature fixed are listed calmly, and only a changed test or a change that is not a plain fix warns", () => {
  show({
    ...ready,
    lowered: [
      {
        record: ".config/constructs.json",
        text: ".config/constructs.json: test-xfail tests/test_a.py: 1 -> removed",
        plain: true,
        look: "The same change edits tests/test_a.py (+2 -9), so read the test.",
      },
      { record: ".config/rule-floor.json", text: ".config/rule-floor.json: a row was rewritten", plain: false },
    ],
  });
  const text = dom.host.textContent ?? "";
  expect(text).toContain("Old problems fixed2");
  expect(text).toContain("The test itself was changed too, so read it. The same change edits tests/test_a.py (+2 -9), so read the test.");
  expect(text).toContain("a row was rewritten (this is not a plain fix of an old problem, so it is yours to decide)");
  dom.render(null);
  show(ready);
  expect(dom.host.textContent).not.toContain("Old problems fixed");
});

test("sending back starts beside the decision, says what it costs, and can be about the whole feature", () => {
  const onAct = show(reviewFixture);
  dom.press("Send back for changes");
  expect(dom.host.textContent).toContain("Nothing is sent until you press Send back.");
  dom.write("the badge is too loud");
  dom.press("Add to the list");
  expect(dom.host.textContent).toContain("About: The whole feature");
  expect(dom.host.textContent).toContain("the factory starts 1 more agent run, paid like any other run");
  dom.press("Send back with 1 comment");
  dom.press("Send it back");
  expect(onAct.mock.calls[0]?.[0]).toMatchObject({
    kind: "send_back",
    comments: [{ type: "change", text: "the badge is too loud", ref: "" }],
  });
});

test("the second step of accepting cannot be confirmed by a double tap, and an accepted feature can be withdrawn with a reason", async () => {
  vi.useFakeTimers();
  const onAct = show({ ...ready, findings: [] }, { confirmHoldMs: 900 });
  dom.press("Accept the feature");
  const confirm = () =>
    [...document.body.querySelectorAll<HTMLButtonElement>("[role=alertdialog] button")].find((b) => b.textContent === "Accept");
  expect(confirm()?.disabled).toBe(true);
  act(() => confirm()?.click());
  expect(onAct).not.toHaveBeenCalled();
  act(() => {
    vi.advanceTimersByTime(900);
  });
  expect(confirm()?.disabled).toBe(false);
  vi.useRealTimers();
  dom.render(null);
  const old = show({ ...ready, approved: true });
  expect(labels()).not.toContain("Withdraw acceptance…");
  dom.render(null);
  const later = show({ ...ready, approved: true, can: ["comment", "withdraw"] });
  dom.press("Withdraw acceptance…");
  expect(dom.host.textContent).toContain("A pull request that was already opened stays open, so close it by hand on GitHub.");
  dom.write("tapped it by accident");
  dom.press("Withdraw acceptance");
  await dom.settle();
  expect(later).toHaveBeenCalledWith({ kind: "withdraw", text: "tapped it by accident" });
  expect(old).not.toHaveBeenCalled();
});

test("an accepted feature shows the way to main, and merging takes a second step with the checked commit", async () => {
  const landing = { step: "ready", tip: "abc", url: "https://github.com/o/r/pull/3", changed: ["serve/fold.py"] };
  const onAct = show({ ...ready, approved: true, can: ["merge"], landing });
  expect(dom.host.querySelector("h1")?.textContent).toBe("Ready to merge.");
  expect(dom.host.querySelector(".k-path")?.getAttribute("aria-label")).toBe("Step 4 of 4, Merge: waiting");
  expect(dom.host.querySelector(".k-path")?.hasAttribute("data-few")).toBe(true);
  expect(dom.host.textContent).toContain("Bringing in main changed 1 file of this feature.");
  expect(dom.host.textContent).not.toContain("git push");
  dom.press("Merge into main…");
  expect(onAct).not.toHaveBeenCalled();
  const confirm = [...document.body.querySelectorAll<HTMLButtonElement>("[role=alertdialog] button")].find(
    (b) => b.textContent === "Merge into main",
  );
  act(() => confirm?.click());
  await dom.settle();
  expect(onAct).toHaveBeenCalledWith({ kind: "merge", tip: "abc", confirm: `merge ${ready.id} into main` });
});

test("a stopped merge names the files and offers to try again only when the server takes it", async () => {
  const stopped = { step: "stopped", stopped: { why: "conflict", files: ["serve/fold.py"] } };
  show({ ...ready, approved: true, landing: stopped });
  expect(dom.host.querySelector("h1")?.textContent).toBe("Merge stopped. Nothing was merged.");
  expect(dom.host.textContent).toContain("Main and this feature change the same lines in 1 file.");
  expect(dom.host.textContent).toContain("Files in conflict");
  expect(labels()).not.toContain("Try again");
  expect(labels()).not.toContain("Merge into main…");
  dom.render(null);
  const onAct = show({ ...ready, approved: true, can: ["retry_landing"], landing: stopped });
  dom.press("Try again");
  await dom.settle();
  expect(onAct).toHaveBeenCalledWith({ kind: "retry_landing" });
  dom.render(null);
  show({ ...ready, approved: true, landing: { step: "off", off: { why: "no_github" } } });
  expect(dom.host.querySelector("h1")?.textContent).toBe("Accepted. The factory cannot merge here.");
  expect(dom.host.textContent).toContain("This project is not connected to GitHub");
  expect(dom.host.querySelector(".k-path")).toBeNull();
});

test("a broken feature shows only that it is broken and why", () => {
  const onAct = show({ ...ready, state: "broken", broken: "spec.json: line 4 is not valid", can: [] });
  expect(dom.host.querySelector("h1")?.textContent).toBe("The factory cannot read this feature.");
  expect(dom.host.textContent).toContain("Broken");
  expect(labels()).toEqual(["Why"]);
  dom.press("Why");
  expect(dom.host.textContent).toContain("spec.json: line 4 is not valid");
  expect(onAct).not.toHaveBeenCalled();
});

test("a preview sits under the headline: a link that opens in a new tab and pictures that swap full size", () => {
  const preview = {
    state: "ready",
    tip: "older",
    links: [{ label: "Open the map", url: "https://host.example/next.html" }],
    pictures: [{ label: "Message", before: "b.png", after: "a.png" }],
  };
  show({ ...ready, preview });
  const link = dom.host.querySelector<HTMLAnchorElement>("a.k-button");
  expect(link?.textContent).toContain("Open the map");
  expect(link?.target).toBe("_blank");
  expect(dom.host.textContent).toContain("This preview is older than the feature.");
  expect([...dom.host.querySelectorAll<HTMLImageElement>(".k-swap-cell img")].map((i) => i.getAttribute("src"))).toEqual([
    "art/b.png",
    "art/a.png",
  ]);
  dom.press("Before");
  const big = () => document.body.querySelector<HTMLImageElement>(".k-swap-stage img");
  expect(big()?.getAttribute("src")).toBe("art/a.png");
  act(() => document.body.querySelector<HTMLButtonElement>(".k-swap-stage")?.click());
  expect(big()?.getAttribute("src")).toBe("art/b.png");
  expect(big()?.alt).toBe("Message, before");
});
