import { AlertDialog } from "@base-ui/react/alert-dialog";
import { type ReactNode, useEffect, useState } from "react";
import { Button } from "./Button";
import "../kit.css";

export interface ConfirmProps {
  open: boolean;
  title: string;
  children: ReactNode;
  confirm: string;
  cancel?: string;
  danger?: boolean;
  holdMs?: number | undefined;
  onConfirm: () => void;
  onClose: () => void;
}

function useHeld(holdMs: number): boolean {
  const [held, setHeld] = useState(holdMs > 0);
  useEffect(() => {
    if (holdMs <= 0) {
      return;
    }
    const timer = setTimeout(() => setHeld(false), holdMs);
    return () => clearTimeout(timer);
  }, [holdMs]);
  return held;
}

function Go({ holdMs, danger, onClick, children }: { holdMs: number; danger: boolean; onClick: () => void; children: ReactNode }) {
  const held = useHeld(holdMs);
  return (
    <Button kind={danger ? "danger" : "primary"} disabled={held} onClick={onClick}>
      {children}
    </Button>
  );
}

export function Confirm({
  open,
  title,
  children,
  confirm,
  cancel = "Cancel",
  danger = true,
  holdMs = 0,
  onConfirm,
  onClose,
}: ConfirmProps) {
  return (
    <AlertDialog.Root open={open} onOpenChange={(next) => (next ? undefined : onClose())}>
      <AlertDialog.Portal>
        <AlertDialog.Backdrop className="k-backdrop" />
        <AlertDialog.Popup className="k-root k-dialog">
          <AlertDialog.Title className="k-dialog-title">{title}</AlertDialog.Title>
          <AlertDialog.Description className="k-dialog-body" render={<div />}>
            {children}
          </AlertDialog.Description>
          <div className="k-dialog-actions">
            <Button onClick={onClose}>{cancel}</Button>
            <Go
              holdMs={holdMs}
              danger={danger}
              onClick={() => {
                onConfirm();
                onClose();
              }}
            >
              {confirm}
            </Go>
          </div>
        </AlertDialog.Popup>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}
