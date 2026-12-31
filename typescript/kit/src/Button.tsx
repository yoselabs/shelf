import { Button as BaseButton } from "@base-ui/react/button";
import type { ReactNode } from "react";

export type ButtonKind = "primary" | "secondary" | "quiet" | "danger";

export interface ButtonProps {
  kind?: ButtonKind;
  small?: boolean;
  type?: "button" | "submit";
  disabled?: boolean;
  label?: string | undefined;
  onClick?: (() => void) | undefined;
  children: ReactNode;
}

export function Button({ kind = "secondary", small = false, type = "button", disabled = false, label, onClick, children }: ButtonProps) {
  return (
    <BaseButton
      className="k-button"
      data-kind={kind}
      data-small={small}
      type={type}
      disabled={disabled}
      aria-label={label}
      onClick={onClick}
    >
      {children}
    </BaseButton>
  );
}
