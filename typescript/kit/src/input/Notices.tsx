import { Toast } from "@base-ui/react/toast";
import type { ReactNode } from "react";
import "../kit.css";
import type { Tone } from "../tone";

export interface Notice {
  title: string;
  detail?: string | undefined;
  tone?: Tone | undefined;
}

export function useNotify(): (n: Notice) => void {
  const manager = Toast.useToastManager();
  return (n) => {
    manager.add({ title: n.title, description: n.detail, type: n.tone ?? "neutral", priority: n.tone === "bad" ? "high" : "low" });
  };
}

function List() {
  const { toasts } = Toast.useToastManager();
  return toasts.map((t) => (
    <Toast.Root key={t.id} toast={t} className="k-notice" data-tone={t.type}>
      <Toast.Content className="k-notice-text">
        <Toast.Title className="k-notice-title" />
        <Toast.Description className="k-notice-detail" />
      </Toast.Content>
      <Toast.Close className="k-button" data-kind="quiet" data-small="true" aria-label="Dismiss">
        Dismiss
      </Toast.Close>
    </Toast.Root>
  ));
}

export function Notices({ children }: { children: ReactNode }) {
  return (
    <Toast.Provider limit={3}>
      {children}
      <Toast.Portal>
        <Toast.Viewport className="k-root k-notices">
          <List />
        </Toast.Viewport>
      </Toast.Portal>
    </Toast.Provider>
  );
}
