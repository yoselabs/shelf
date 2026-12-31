import type { ComponentPropsWithoutRef } from "react";
import { cx } from "../cx";
import "../kit.css";
import type { Tone } from "../tone";

type Span = ComponentPropsWithoutRef<"span">;

export function Badge({ tone = "neutral", className, ...rest }: Span & { tone?: Tone }) {
  return <span className={cx("k-badge", className)} data-tone={tone} {...rest} />;
}

export function Dot({ tone = "neutral" }: { tone?: Tone }) {
  return <span className="k-dot" data-tone={tone} aria-hidden="true" />;
}

export function Status({ tone = "neutral", className, children, ...rest }: Span & { tone?: Tone }) {
  return (
    <span className={cx("k-status", className)} data-tone={tone} {...rest}>
      <Dot tone={tone} />
      {children}
    </span>
  );
}

export function Unknown({ why }: { why: string }) {
  return (
    <span className="k-unknown" title={why}>
      <span aria-hidden="true">–</span>
      <span className="k-sr">{why}</span>
    </span>
  );
}
