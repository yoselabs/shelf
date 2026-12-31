import { Button as BaseButton } from "@base-ui/react/button";
import type { ComponentPropsWithoutRef } from "react";
import { cx } from "../cx";
import "../kit.css";

export type ButtonKind = "primary" | "secondary" | "quiet" | "danger";

export interface ButtonProps extends ComponentPropsWithoutRef<"button"> {
  kind?: ButtonKind;
  small?: boolean;
  pending?: boolean;
}

export function Button({ kind = "secondary", small = false, pending = false, type = "button", disabled, className, ...rest }: ButtonProps) {
  return (
    <BaseButton
      className={cx("k-button", className)}
      data-kind={kind}
      data-small={small}
      data-pending={pending || undefined}
      type={type}
      disabled={disabled || pending}
      {...rest}
    />
  );
}

export function ShowMore({ hidden, open, onToggle, what }: { hidden: number; open: boolean; onToggle: () => void; what: string }) {
  if (hidden <= 0) {
    return null;
  }
  return (
    <div className="k-show-more">
      <Button kind="quiet" small aria-expanded={open} onClick={onToggle}>
        {open ? "Show fewer" : `Show ${hidden} more ${what}`}
      </Button>
    </div>
  );
}
