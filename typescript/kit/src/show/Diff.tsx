import "../kit.css";

export type DiffMark = "same" | "added" | "removed" | "note";

export interface DiffLine {
  id: string;
  mark: DiffMark;
  text: string;
  oldNo?: number | undefined;
  newNo?: number | undefined;
}

const SIGN: Record<DiffMark, string> = { same: " ", added: "+", removed: "-", note: "" };
const SAID: Record<DiffMark, string> = { same: "", added: "added: ", removed: "removed: ", note: "" };

export function diffLines(patch: string): DiffLine[] {
  let oldNo = 0;
  let newNo = 0;
  return patch.split("\n").map((raw, i): DiffLine => {
    const id = String(i);
    const hunk = /^@@ -(\d+)(?:,\d+)? \+(\d+)/.exec(raw);
    if (hunk) {
      oldNo = Number(hunk[1]) - 1;
      newNo = Number(hunk[2]) - 1;
      return { id, mark: "note", text: raw };
    }
    if (raw.startsWith("+") && !raw.startsWith("+++")) {
      newNo += 1;
      return { id, mark: "added", text: raw.slice(1), newNo };
    }
    if (raw.startsWith("-") && !raw.startsWith("---")) {
      oldNo += 1;
      return { id, mark: "removed", text: raw.slice(1), oldNo };
    }
    if (raw.startsWith(" ")) {
      oldNo += 1;
      newNo += 1;
      return { id, mark: "same", text: raw.slice(1), oldNo, newNo };
    }
    return { id, mark: "note", text: raw };
  });
}

export function Diff({ label, lines }: { label: string; lines: DiffLine[] }) {
  return (
    <section className="k-diff" aria-label={label}>
      {lines.map((l) => (
        <div key={l.id} className="k-diff-line" data-mark={l.mark}>
          <span className="k-diff-no" aria-hidden="true">
            {l.oldNo ?? ""}
          </span>
          <span className="k-diff-no" aria-hidden="true">
            {l.newNo ?? ""}
          </span>
          <span className="k-diff-sign" aria-hidden="true">
            {SIGN[l.mark]}
          </span>
          <code className="k-diff-text">
            <span className="k-sr">{SAID[l.mark]}</span>
            {l.text}
          </code>
        </div>
      ))}
    </section>
  );
}

export function CodeBlock({ label, text }: { label: string; text: string }) {
  return (
    <figure className="k-code-block" aria-label={label}>
      <pre>
        <code>{text}</code>
      </pre>
    </figure>
  );
}
