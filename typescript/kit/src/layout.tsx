import type { ReactNode } from "react";
import type { Tone } from "./tone";

export type Gap = 1 | 2 | 3 | 4 | 5 | 6;

export function Stack({ gap = 3, children }: { gap?: Gap; children: ReactNode }) {
  return (
    <div className="k-stack" data-gap={gap}>
      {children}
    </div>
  );
}

export function Inline({ gap = 2, wrap = true, children }: { gap?: Gap; wrap?: boolean; children: ReactNode }) {
  return (
    <div className="k-inline" data-gap={gap} data-wrap={wrap}>
      {children}
    </div>
  );
}

export function Page({ children }: { children: ReactNode }) {
  return <div className="k-page">{children}</div>;
}

export function Card({ tone, children }: { tone?: Tone | undefined; children: ReactNode }) {
  return (
    <div className="k-card" data-tone={tone}>
      {children}
    </div>
  );
}

export interface SectionProps {
  title: string;
  count?: number | undefined;
  tone?: Tone | undefined;
  note?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
}

export function Section({ title, count, tone, note, action, children }: SectionProps) {
  return (
    <section className="k-section" data-tone={tone}>
      <div className="k-section-head">
        <h2 className="k-section-title">
          {title}
          {count === undefined ? null : <span className="k-section-count">{count}</span>}
        </h2>
        {note ? <span className="k-section-note">{note}</span> : null}
        {action ? <span className="k-section-action">{action}</span> : null}
      </div>
      {children}
    </section>
  );
}

export function Muted({ children }: { children: ReactNode }) {
  return <span className="k-muted">{children}</span>;
}

export function Code({ children }: { children: ReactNode }) {
  return <code className="k-code">{children}</code>;
}

export function Clip({ children, title, lines = 1 }: { children: ReactNode; title: string; lines?: 1 | 2 }) {
  return (
    <span className="k-clip" data-lines={lines} title={title}>
      {children}
    </span>
  );
}

export interface FactItem {
  label: string;
  value: ReactNode;
  note?: string | undefined;
}

export function Facts({ items }: { items: FactItem[] }) {
  return (
    <dl className="k-facts">
      {items.map((f) => (
        <div key={f.label} className="k-fact">
          <dt>{f.label}</dt>
          <dd>
            <span className="k-fact-value">{f.value}</span>
            {f.note ? <span className="k-fact-note">{f.note}</span> : null}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function Headline({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <h1 className="k-headline" data-tone={tone}>
      {children}
    </h1>
  );
}
