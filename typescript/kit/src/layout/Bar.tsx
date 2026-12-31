import type { ReactNode } from "react";
import "../kit.css";

export function Bar({ title, state, children }: { title: ReactNode; state?: ReactNode; children?: ReactNode }) {
  return (
    <div className="k-root k-bar">
      <strong className="k-bar-title">{title}</strong>
      {state ? <span className="k-bar-state">{state}</span> : null}
      <span className="k-bar-actions">{children}</span>
    </div>
  );
}
