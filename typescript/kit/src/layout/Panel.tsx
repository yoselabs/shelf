import { Drawer } from "@base-ui/react/drawer";
import type { ReactNode } from "react";
import "../kit.css";

export interface PanelProps {
  open: boolean;
  title: ReactNode;
  note?: ReactNode;
  actions?: ReactNode;
  onClose: () => void;
  children: ReactNode;
}

export function Panel({ open, title, note, actions, onClose, children }: PanelProps) {
  return (
    <Drawer.Root open={open} swipeDirection="right" onOpenChange={(next) => (next ? undefined : onClose())}>
      <Drawer.Portal>
        <Drawer.Backdrop className="k-backdrop" data-quiet="true" />
        <Drawer.Viewport className="k-panel-view">
          <Drawer.Popup className="k-root k-panel">
            <div className="k-panel-head">
              <div className="k-panel-titles">
                <Drawer.Title className="k-panel-title">{title}</Drawer.Title>
                {note ? <Drawer.Description className="k-section-note">{note}</Drawer.Description> : null}
              </div>
              {actions}
              <Drawer.Close className="k-button" data-kind="quiet" data-small="true">
                Close
              </Drawer.Close>
            </div>
            <div className="k-panel-body">{children}</div>
          </Drawer.Popup>
        </Drawer.Viewport>
      </Drawer.Portal>
    </Drawer.Root>
  );
}
