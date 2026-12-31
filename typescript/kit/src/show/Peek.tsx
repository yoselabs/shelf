import { Popover } from "@base-ui/react/popover";
import type { ReactNode } from "react";
import "../kit.css";

export function Peek({ title, children, content }: { title?: ReactNode; children: ReactNode; content: ReactNode }) {
  return (
    <Popover.Root>
      <Popover.Trigger className="k-peek-trigger" openOnHover delay={200}>
        {children}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner className="k-pos" sideOffset={6} align="start" collisionPadding={8}>
          <Popover.Popup className="k-root k-peek">
            {title ? <Popover.Title className="k-peek-title">{title}</Popover.Title> : null}
            {content}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}
