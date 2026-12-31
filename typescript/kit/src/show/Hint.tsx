import { Popover } from "@base-ui/react/popover";
import type { ReactNode } from "react";
import "../kit.css";

export function Hint({ about, children }: { about: ReactNode; children: ReactNode }) {
  return (
    <Popover.Root>
      <Popover.Trigger className="k-hint" openOnHover delay={250}>
        {children}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner className="k-pos" sideOffset={6}>
          <Popover.Popup className="k-root k-tip">
            <Popover.Description render={<span />}>{about}</Popover.Description>
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}
