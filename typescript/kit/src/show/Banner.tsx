import type { ReactNode } from "react";
import { cx } from "../cx";
import "../kit.css";
import type { Tone } from "../tone";

export interface BannerProps {
  tone?: Tone;
  title: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
  className?: string | undefined;
}

export function Banner({ tone = "info", title, children, action, className }: BannerProps) {
  return (
    <div className={cx("k-root k-banner", className)} data-tone={tone} role={tone === "bad" ? "alert" : "status"}>
      <div className="k-banner-text">
        <strong>{title}</strong>
        {children ? <span>{children}</span> : null}
      </div>
      {action}
    </div>
  );
}

export function Empty({ title, children, action }: { title: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="k-empty-state">
      <strong>{title}</strong>
      {children ? <span>{children}</span> : null}
      {action}
    </div>
  );
}
