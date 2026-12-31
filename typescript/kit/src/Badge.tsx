import type { ReactNode } from "react";
import type { Tone } from "./tone";

export function Badge({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span className="k-badge" data-tone={tone}>
      {children}
    </span>
  );
}

export function Dot({ tone = "neutral" }: { tone?: Tone }) {
  return <span className="k-dot" data-tone={tone} aria-hidden="true" />;
}

export function Status({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span className="k-status" data-tone={tone}>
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
