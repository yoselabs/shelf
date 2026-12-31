import type { ReactNode } from "react";
import type { Tone } from "../tone";
import "../kit.css";

export function Row({
  lead,
  aside,
  tone,
  children,
}: {
  lead?: ReactNode;
  aside?: ReactNode;
  tone?: Tone | undefined;
  children: ReactNode;
}) {
  return (
    <div className="k-row" data-tone={tone}>
      <span className="k-row-lead">{lead}</span>
      <div className="k-row-main">{children}</div>
      {aside ? <span className="k-row-aside">{aside}</span> : null}
    </div>
  );
}
