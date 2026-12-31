import { Meter } from "@base-ui/react/meter";
import "../kit.css";
import { Unknown } from "./Status";

export interface AgainstProps {
  label: string;
  value: number | null;
  usual?: number | undefined;
  high?: number | undefined;
  format: (n: number) => string;
  warmAt?: number;
  hotAt?: number;
}

export const heatOf = (ratio: number, warmAt = 1.5, hotAt = 2): "calm" | "warm" | "hot" => {
  if (ratio >= hotAt) {
    return "hot";
  }
  return ratio > warmAt ? "warm" : "calm";
};

export function Against({ label, value, usual, high, format, warmAt, hotAt }: AgainstProps) {
  if (value === null || !Number.isFinite(value)) {
    return (
      <span className="k-against">
        <Unknown why={`${label} not reported`} />
      </span>
    );
  }
  if (!(usual && usual > 0)) {
    return (
      <span className="k-against" title="No usual value yet to compare with">
        <span className="k-against-value">{format(value)}</span>
      </span>
    );
  }
  const ratio = value / usual;
  const scale = usual * 2;
  const said = `${format(value)}, ${ratio.toFixed(1)} times the usual ${format(usual)}`;
  return (
    <span
      className="k-against"
      data-heat={heatOf(ratio, warmAt, hotAt)}
      data-over={value > scale || undefined}
      title={`${format(value)} against a usual ${format(usual)}${high ? `, rarely above ${format(high)}` : ""}`}
    >
      <span className="k-against-value">{format(value)}</span>
      <Meter.Root
        className="k-meter"
        value={Math.max(0, Math.min(value, scale))}
        max={scale}
        aria-label={label}
        getAriaValueText={() => said}
      >
        <Meter.Track className="k-meter-track">
          <Meter.Indicator className="k-meter-fill" />
        </Meter.Track>
        <span className="k-meter-mark" />
      </Meter.Root>
      <span className="k-against-ratio">{ratio >= 100 ? "99+" : ratio.toFixed(1)}×</span>
    </span>
  );
}
