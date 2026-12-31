import type { ComponentPropsWithoutRef } from "react";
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
