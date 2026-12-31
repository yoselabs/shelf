import { Popover } from "@base-ui/react/popover";
import type { ReactNode } from "react";

export function Peek({
  label,
  title,
  children,
  content,
}: {
  label: string;
  title?: string | undefined;
  children: ReactNode;
  content: ReactNode;
}) {
  return (
    <Popover.Root>
      <Popover.Trigger className="k-peek-trigger" openOnHover delay={200} aria-label={label}>
        {children}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner className="k-peek-pos" sideOffset={6} align="start">
          <Popover.Popup className="k-peek">
            {title ? <Popover.Title className="k-peek-title">{title}</Popover.Title> : null}
            {content}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}
