import { Collapsible } from "@base-ui/react/collapsible";
import type { ReactNode } from "react";
import "../kit.css";
import type { Tone } from "../tone";

export interface ItemProps {
  title: ReactNode;
  line?: ReactNode;
  aside?: ReactNode;
  tone?: Tone | undefined;
  open?: boolean | undefined;
  lead?: ReactNode;
  strip?: ReactNode;
  children?: ReactNode;
}

const has = (n: ReactNode): boolean => n !== undefined && n !== null && n !== false && n !== "";

function Head({ title, line, aside, lead, strip }: ItemProps) {
  return (
    <>
      <span className="k-item-words">
        <span className="k-item-title">{title}</span>
        {has(line) ? <span className="k-item-line">{line}</span> : null}
      </span>
      {has(lead) || has(aside) ? (
        <span className="k-item-aside">
          {has(lead) ? <span className="k-item-lead">{lead}</span> : null}
          {aside}
        </span>
      ) : null}
      {has(strip) ? <span className="k-item-strip">{strip}</span> : null}
    </>
  );
}

export function Item(p: ItemProps) {
  if (p.children === undefined || p.children === null) {
    return (
      <div className="k-item" data-tone={p.tone}>
        <div className="k-item-head k-item-plain">
          <Head {...p} />
        </div>
      </div>
    );
  }
  return (
    <Collapsible.Root className="k-item" data-tone={p.tone} defaultOpen={p.open ?? false}>
      <Collapsible.Trigger className="k-item-head">
        <span className="k-details-mark" aria-hidden="true" />
        <Head {...p} />
      </Collapsible.Trigger>
      <Collapsible.Panel className="k-item-body">{p.children}</Collapsible.Panel>
    </Collapsible.Root>
  );
}

export function Items({ label, children }: { label: string; children: ReactNode }) {
  return (
    <section className="k-items" aria-label={label}>
      {children}
    </section>
  );
}
