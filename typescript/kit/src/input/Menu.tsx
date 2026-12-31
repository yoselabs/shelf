import { Menu as Base } from "@base-ui/react/menu";
import type { ReactNode } from "react";
import "../kit.css";

export interface MenuItem {
  id: string;
  label: string;
  note?: string | undefined;
  danger?: boolean | undefined;
  disabled?: boolean | undefined;
  onPick: () => void;
}

export function Menu({ label, items, small = false }: { label: ReactNode; items: MenuItem[]; small?: boolean }) {
  return (
    <Base.Root>
      <Base.Trigger className="k-button" data-kind="secondary" data-small={small}>
        {label}
      </Base.Trigger>
      <Base.Portal>
        <Base.Positioner className="k-pos" sideOffset={4} align="end" collisionPadding={8}>
          <Base.Popup className="k-root k-menu">
            {items.map((i) => (
              <Base.Item key={i.id} className="k-menu-item" data-danger={i.danger || undefined} disabled={i.disabled} onClick={i.onPick}>
                <span>{i.label}</span>
                {i.note ? <span className="k-menu-note">{i.note}</span> : null}
              </Base.Item>
            ))}
          </Base.Popup>
        </Base.Positioner>
      </Base.Portal>
    </Base.Root>
  );
}
