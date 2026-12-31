import type { ComponentPropsWithoutRef } from "react";
import { cx } from "../cx";
import "../kit.css";
import type { Tone } from "../tone";

export interface TextProps extends ComponentPropsWithoutRef<"span"> {
  as?: "span" | "p" | "div" | "strong";
  size?: "caption" | "body" | "lead" | "title";
  tone?: "muted" | "faint" | Tone | undefined;
  strong?: boolean;
  num?: boolean;
  lines?: 1 | 2 | undefined;
}

export function Text({ as: As = "span", size, tone, strong, num, lines, className, ...rest }: TextProps) {
  return (
    <As
      className={cx("k-text", className)}
      data-size={size}
      data-tone={tone}
      data-strong={strong}
      data-num={num}
      data-lines={lines}
      {...rest}
    />
  );
}

export function Code({ className, ...rest }: ComponentPropsWithoutRef<"code">) {
  return <code className={cx("k-code", className)} {...rest} />;
}

export function Headline({ className, ...rest }: ComponentPropsWithoutRef<"h1">) {
  return <h1 className={cx("k-headline", className)} {...rest} />;
}
