import { AlertDialog } from "@base-ui/react/alert-dialog";
import type { ReactNode } from "react";
import { Button } from "./Button";
import "../kit.css";

export interface ConfirmProps {
  open: boolean;
  title: string;
  children: ReactNode;
  confirm: string;
  cancel?: string;
  danger?: boolean;
  onConfirm: () => void;
  onClose: () => void;
}

export function Confirm({ open, title, children, confirm, cancel = "Cancel", danger = true, onConfirm, onClose }: ConfirmProps) {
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
            <Button
              kind={danger ? "danger" : "primary"}
              onClick={() => {
                onConfirm();
                onClose();
              }}
            >
              {confirm}
            </Button>
          </div>
        </AlertDialog.Popup>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}
