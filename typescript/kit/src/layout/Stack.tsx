import type { ComponentPropsWithoutRef, CSSProperties, ReactNode } from "react";
import { cx } from "../cx";
import "../kit.css";

export type Gap = 0 | 1 | 2 | 3 | 4 | 5 | 6;
type Box = ComponentPropsWithoutRef<"div">;

export function Stack({ gap = 3, className, ...rest }: Box & { gap?: Gap }) {
  return <div className={cx("k-stack", className)} data-gap={gap} {...rest} />;
}

export interface InlineProps extends Box {
  gap?: Gap;
  justify?: "start" | "end" | "between";
  align?: "center" | "baseline" | "start";
  nowrap?: boolean;
}

export function Inline({ gap = 2, justify, align, nowrap, className, ...rest }: InlineProps) {
  return (
    <div className={cx("k-inline", className)} data-gap={gap} data-justify={justify} data-align={align} data-nowrap={nowrap} {...rest} />
  );
}

export function Grid({ gap = 3, min, max = "1fr", className, style, ...rest }: Box & { gap?: Gap; min: string; max?: string }) {
  const vars = { "--k-grid-min": min, "--k-grid-max": max, ...style } as CSSProperties;
  return <div className={cx("k-grid", className)} data-gap={gap} style={vars} {...rest} />;
}

export function Page({ className, ...rest }: Box) {
  return <div className={cx("k-root k-page", className)} {...rest} />;
}

export function Split({ aside, children }: { aside: ReactNode; children: ReactNode }) {
  return (
    <div className="k-split">
      <div className="k-split-main">{children}</div>
      <aside className="k-split-aside">{aside}</aside>
    </div>
  );
}
