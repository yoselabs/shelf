// @vitest-environment jsdom

import { act } from "react";
import { expect, test, vi } from "vitest";
import { Choice } from "../input/Choice";
import { Menu } from "../input/Menu";
import { Notices, useNotify } from "../input/Notices";
import { Details } from "../layout/Details";
import { Panel } from "../layout/Panel";
import { Tabs } from "../layout/Tabs";
import { Banner, Empty } from "../show/Banner";
import { CodeBlock, Diff, diffLines } from "../show/Diff";
import { Link } from "../show/Link";
import { Swap } from "../show/Swap";
import { Track } from "../show/Track";
import { stage } from "./stage";

const dom = stage();
const render = (node: React.ReactNode) => act(() => dom.root.render(node));
const one = (s: string, within: ParentNode = document) => {
  const e = within.querySelector<HTMLElement>(s);
  if (!e) {
    throw new Error(`nothing matches ${s}`);
  }
  return e;
};

test("tabs name their list, show a count only when there is one, and report the picked tab", () => {
  const onChange = vi.fn();
  render(
    <Tabs
      label="Screens"
      value="home"
      onChange={onChange}
      items={[
        { id: "home", label: "Briefing", count: 3 },
        { id: "floor", label: "Floor", count: 0 },
      ]}
    />,
  );
  expect(one("[role=tablist]").getAttribute("aria-label")).toBe("Screens");
  expect([...dom.host.querySelectorAll("[role=tab]")].map((t) => t.textContent)).toEqual(["Briefing3", "Floor"]);
  act(() => one("[role=tab]:last-child").click());
  expect(onChange).toHaveBeenCalledWith("floor");
});

test("a side panel has a title, a way out, and is gone when closed", () => {
  const onClose = vi.fn();
  render(
    <Panel open title="put keeps key order" note="OGY-212" onClose={onClose}>
      body
    </Panel>,
  );
  const panel = one("[role=dialog]");
  expect(panel.textContent).toContain("put keeps key order");
  expect(panel.textContent).toContain("OGY-212");
  act(() => [...panel.querySelectorAll("button")].find((b) => b.textContent === "Close")?.click());
  expect(onClose).toHaveBeenCalled();
});

test("a menu lists its actions with a note each and runs the picked one", () => {
  const onPick = vi.fn();
  render(<Menu label="Run actions" items={[{ id: "stop", label: "Stop the run", note: "Keeps the work so far", danger: true, onPick }]} />);
  act(() => one("button", dom.host).click());
  const item = one("[role=menuitem]");
  expect(item.textContent).toBe("Stop the runKeeps the work so far");
  act(() => item.click());
  expect(onPick).toHaveBeenCalled();
});

function Speak() {
  const notify = useNotify();
  return (
    <button type="button" onClick={() => notify({ title: "Answer sent", detail: "SHF-641 continues.", tone: "ok" })}>
      go
    </button>
  );
}

test("a notice says what happened in a title and a detail", () => {
  render(
    <Notices>
      <Speak />
    </Notices>,
  );
  act(() => one("button", dom.host).click());
  const notice = one(".k-notice");
  expect(notice.dataset.tone).toBe("ok");
  expect(notice.textContent).toContain("Answer sent");
  expect(notice.textContent).toContain("SHF-641 continues.");
});

test("details stay folded until asked, and a choice reports only real options", () => {
  const onChange = vi.fn();
  render(
    <>
      <Details summary="Raw event">hidden words</Details>
      <Choice
        label="Density"
        value="some"
        onChange={onChange}
        options={[
          { id: "some", label: "Summary" },
          { id: "all", label: "Everything" },
        ]}
      />
    </>,
  );
  expect(dom.host.textContent).not.toContain("hidden words");
  act(() => one(".k-details-summary").click());
  expect(dom.host.textContent).toContain("hidden words");
  const [some, all] = [...dom.host.querySelectorAll<HTMLElement>(".k-choice-item")];
  expect(some?.getAttribute("aria-pressed")).toBe("true");
  act(() => all?.click());
  expect(onChange).toHaveBeenCalledWith("all");
  act(() => some?.click());
  expect(onChange).toHaveBeenCalledTimes(1);
});

test("a banner speaks up only when it is bad news; an empty state says what to do", () => {
  render(
    <>
      <Banner tone="bad" title="The factory is not answering." action={<button type="button">Retry</button>}>
        Last heard 2 minutes ago.
      </Banner>
      <Banner title="Sample data." />
      <Empty title="No features yet." action={<button type="button">Start one</button>}>
        A feature groups the subtasks of one idea.
      </Empty>
      <Link href="https://example.com/pr/1">PR 1</Link>
      <Link href="#run">Run</Link>
    </>,
  );
  expect(one("[role=alert]").textContent).toBe("The factory is not answering.Last heard 2 minutes ago.Retry");
  expect(one("[role=status]").textContent).toBe("Sample data.");
  expect(one(".k-empty-state").textContent).toContain("A feature groups");
  const [out, inside] = [...dom.host.querySelectorAll("a")];
  expect(out?.target).toBe("_blank");
  expect(out?.textContent).toBe("PR 1 (opens in a new tab)");
  expect(inside?.target).toBe("");
});

test("a patch becomes numbered lines that say added or removed in words", () => {
  const lines = diffLines("--- a/x.py\n+++ b/x.py\n@@ -3,2 +3,2 @@ def f():\n keep\n-old\n+new\nnot a diff line");
  expect(lines.map((l) => l.mark)).toEqual(["note", "note", "note", "same", "removed", "added", "note"]);
  expect(lines[3]).toMatchObject({ oldNo: 3, newNo: 3, text: "keep" });
  expect(lines[4]).toMatchObject({ oldNo: 4, text: "old" });
  expect(lines[5]).toMatchObject({ newNo: 4, text: "new" });
  render(
    <>
      <Diff label="Changes to x.py" lines={lines} />
      <CodeBlock label="Command" text="just check" />
    </>,
  );
  expect(one(".k-diff").getAttribute("aria-label")).toBe("Changes to x.py");
  expect(one(".k-diff-line[data-mark=added] code").textContent).toBe("added: new");
  expect(one(".k-code-block").textContent).toBe("just check");
});

test("a track places spans by time, clamps them to its window, and opens one when asked", () => {
  const onPick = vi.fn();
  const spans = [
    { id: "a", from: 0, to: 50, label: "Implement, 50s" },
    { id: "b", from: 50, to: 400, label: "Waiting for quota", waiting: true, tone: "warn" as const },
  ];
  render(<Track label="Run timeline" from={0} to={100} spans={spans} onPick={onPick} />);
  const [a, b] = [...dom.host.querySelectorAll<HTMLElement>(".k-span")];
  expect(a?.style.width).toBe("50%");
  expect(b?.style.left).toBe("50%");
  expect(b?.style.width).toBe("50%");
  expect(b?.dataset.waiting).toBe("true");
  act(() => a?.click());
  expect(onPick).toHaveBeenCalledWith("a");
  render(<Track label="Run timeline" from={5} to={5} spans={spans} />);
  expect(one("span.k-span", dom.host).getAttribute("aria-label")).toBe("Implement, 50s");
  expect(one("span.k-span", dom.host).style.width).toBe("0.5%");
});

test("a swap without a before picture says so and cannot be flipped", () => {
  dom.render(<Swap label="Map" after="a.png" />);
  expect(dom.host.querySelector(".k-swap-tag")?.textContent).toBe("New");
  dom.press("Map");
  expect(document.body.querySelector<HTMLButtonElement>(".k-swap-stage")?.disabled).toBe(true);
  expect(document.body.textContent).toContain("No before picture.");
  dom.render(null);
  dom.render(<Swap label="Map" before="b.png" after="a.png" />);
  dom.press("Map");
  const pressed = () => document.body.querySelector("[aria-pressed=true]")?.textContent;
  expect(pressed()).toBe("After");
  const before = [...document.body.querySelectorAll<HTMLButtonElement>(".k-swap-sides button")][0];
  act(() => before?.click());
  expect(pressed()).toBe("Before");
  expect(document.body.querySelector<HTMLImageElement>(".k-swap-stage img")?.getAttribute("src")).toBe("b.png");
});
