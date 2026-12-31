import { Tooltip } from "@base-ui/react/tooltip";
import type { ReactNode } from "react";

export function Hint({ about, children }: { about: string; children: ReactNode }) {
  return (
    <Tooltip.Root>
      <Tooltip.Trigger className="k-hint" delay={250}>
        {children}
      </Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Positioner className="k-peek-pos" sideOffset={6}>
          <Tooltip.Popup className="k-tip">{about}</Tooltip.Popup>
        </Tooltip.Positioner>
      </Tooltip.Portal>
    </Tooltip.Root>
  );
}
