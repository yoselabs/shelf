import type { ComponentPropsWithoutRef } from "react";
import { cx } from "../cx";
import "../kit.css";
import type { Tone } from "../tone";

export function Card({ tone, className, ...rest }: ComponentPropsWithoutRef<"div"> & { tone?: Tone | undefined }) {
  return <div className={cx("k-card", className)} data-tone={tone} {...rest} />;
}
