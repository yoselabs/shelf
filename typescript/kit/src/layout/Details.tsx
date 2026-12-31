import { Collapsible } from "@base-ui/react/collapsible";
import type { ReactNode } from "react";
import "../kit.css";

export function Details({ summary, open, children }: { summary: ReactNode; open?: boolean; children: ReactNode }) {
  return (
    <Collapsible.Root className="k-details" defaultOpen={open ?? false}>
      <Collapsible.Trigger className="k-details-summary">
        <span className="k-details-mark" aria-hidden="true" />
        {summary}
      </Collapsible.Trigger>
      <Collapsible.Panel className="k-details-body">{children}</Collapsible.Panel>
    </Collapsible.Root>
  );
}
