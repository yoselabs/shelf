import type { ComponentPropsWithoutRef, ReactNode } from "react";
import { cx } from "../cx";
import "../kit.css";

export function Link({ className, href, children, ...rest }: ComponentPropsWithoutRef<"a">) {
  const outside = href?.startsWith("http") ?? false;
  return (
    <a className={cx("k-link", className)} href={href} {...(outside ? { target: "_blank", rel: "noreferrer" } : {})} {...rest}>
      {children}
      {outside ? <span className="k-sr"> (opens in a new tab)</span> : null}
    </a>
  );
}

export function LinkButton({ href, kind = "primary", children }: { href: string; kind?: "primary" | "secondary"; children: ReactNode }) {
  return (
    <a className="k-button k-button-link" data-kind={kind} href={href} target="_blank" rel="noreferrer">
      {children}
      <span className="k-sr"> (opens in a new tab)</span>
    </a>
  );
}
