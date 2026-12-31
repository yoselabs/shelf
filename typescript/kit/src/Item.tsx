import { Collapsible } from "@base-ui/react/collapsible";
import type { ReactNode } from "react";
import "./kit.css";
import type { Tone } from "./tone";

export interface ItemProps {
  title: ReactNode;
  line?: ReactNode;
  aside?: ReactNode;
  tone?: Tone | undefined;
  open?: boolean | undefined;
  children: ReactNode;
}

export function Item({ title, line, aside, tone, open, children }: ItemProps) {
  return (
    <Collapsible.Root className="k-item" data-tone={tone} defaultOpen={open ?? false}>
      <Collapsible.Trigger className="k-item-head">
        <span className="k-details-mark" aria-hidden="true" />
        <span className="k-item-words">
          <span className="k-item-title">{title}</span>
          {line ? <span className="k-item-line">{line}</span> : null}
        </span>
        {aside ? <span className="k-item-aside">{aside}</span> : null}
      </Collapsible.Trigger>
      <Collapsible.Panel className="k-item-body">{children}</Collapsible.Panel>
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
