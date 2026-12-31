import { type ComponentPropsWithoutRef, type ReactNode, useId } from "react";
import { cx } from "../cx";
import "../kit.css";
import type { Tone } from "../tone";

export interface SectionProps extends Omit<ComponentPropsWithoutRef<"section">, "title"> {
  title: ReactNode;
  level?: 2 | 3;
  count?: number | undefined;
  tone?: Tone | undefined;
  note?: ReactNode;
  action?: ReactNode;
}

export function Section({ title, level = 2, count, tone, note, action, className, children, ...rest }: SectionProps) {
  const id = useId();
  const Heading = level === 2 ? "h2" : "h3";
  return (
    <section className={cx("k-section", className)} data-tone={tone} aria-labelledby={id} {...rest}>
      <div className="k-section-head">
        <Heading className="k-section-title" id={id}>
          {title}
          {count === undefined ? null : <span className="k-section-count">{count}</span>}
        </Heading>
        {note ? <span className="k-section-note">{note}</span> : null}
        {action ? <span className="k-section-action">{action}</span> : null}
      </div>
      {children}
    </section>
  );
}
