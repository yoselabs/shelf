import { Dialog } from "@base-ui/react/dialog";
import { useState } from "react";
import "../kit.css";

export interface SwapProps {
  label: string;
  before?: string | undefined;
  after: string;
}

type Side = "before" | "after";
const OTHER: Record<Side, Side> = { before: "after", after: "before" };
const NAMES: Record<Side, string> = { before: "Before", after: "After" };

function Thumb({ src, name }: { src: string; name: string }) {
  return (
    <span className="k-swap-cell">
      <img src={src} alt="" loading="lazy" />
      <span className="k-swap-tag">{name}</span>
    </span>
  );
}

function Sides({ side, onPick }: { side: Side; onPick: (s: Side) => void }) {
  return (
    <fieldset className="k-swap-sides">
      <legend className="k-sr">Which picture</legend>
      {(["before", "after"] as const).map((s) => (
        <button key={s} type="button" className="k-button" data-small="true" aria-pressed={side === s} onClick={() => onPick(s)}>
          {NAMES[s]}
        </button>
      ))}
    </fieldset>
  );
}

export function Swap({ label, before, after }: SwapProps) {
  const [side, setSide] = useState<Side>("after");
  const shown = before === undefined ? "after" : side;
  const src = shown === "before" && before !== undefined ? before : after;
  return (
    <Dialog.Root onOpenChange={(open) => (open ? setSide("after") : undefined)}>
      <Dialog.Trigger className="k-swap-thumb" aria-label={`${label}: open full size`}>
        <span className="k-swap-pair">
          {before === undefined ? null : <Thumb src={before} name="Before" />}
          <Thumb src={after} name={before === undefined ? "New" : "After"} />
        </span>
        <span className="k-swap-label">{label}</span>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Backdrop className="k-backdrop" />
        <Dialog.Popup className="k-root k-swap">
          <div className="k-swap-head">
            <Dialog.Title className="k-swap-title">{label}</Dialog.Title>
            <Dialog.Close className="k-button" data-kind="quiet" data-small="true">
              Close
            </Dialog.Close>
          </div>
          <button
            type="button"
            className="k-swap-stage"
            disabled={before === undefined}
            aria-label={`Showing ${NAMES[shown].toLowerCase()}. Swap`}
            onClick={() => setSide(OTHER[shown])}
          >
            <img src={src} alt={`${label}, ${NAMES[shown].toLowerCase()}`} />
          </button>
          {before === undefined ? <span className="k-swap-note">No before picture.</span> : <Sides side={shown} onPick={setSide} />}
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
