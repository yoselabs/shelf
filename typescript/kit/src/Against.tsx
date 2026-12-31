import { Meter } from "@base-ui/react/meter";
import { Unknown } from "./Badge";

export interface AgainstProps {
  label: string;
  value: number | null;
  usual?: number | undefined;
  high?: number | undefined;
  format: (n: number) => string;
}

export const heatOf = (ratio: number): "calm" | "warm" | "hot" => {
  if (ratio >= 2) {
    return "hot";
  }
  return ratio > 1.5 ? "warm" : "calm";
};

export function Against({ label, value, usual, high, format }: AgainstProps) {
  if (value === null) {
    return <Unknown why={`${label} not reported`} />;
  }
  if (!usual) {
    return (
      <span className="k-against" title="No usual value yet to compare with">
        <span className="k-num">{format(value)}</span>
      </span>
    );
  }
  const ratio = value / usual;
  const scale = usual * 2;
  const said = `${format(value)}, ${ratio.toFixed(1)} times the usual ${format(usual)}`;
  return (
    <span
      className="k-against"
      data-heat={heatOf(ratio)}
      title={`${format(value)} against a usual ${format(usual)}${high ? `, rarely above ${format(high)}` : ""}`}
    >
      <span className="k-num">{format(value)}</span>
      <Meter.Root className="k-meter" value={Math.min(value, scale)} max={scale} aria-label={label} getAriaValueText={() => said}>
        <Meter.Track className="k-meter-track">
          <Meter.Indicator className="k-meter-fill" />
          <span className="k-meter-mark" />
        </Meter.Track>
      </Meter.Root>
      <span className="k-against-ratio">{ratio.toFixed(1)}×</span>
    </span>
  );
}

export interface GaugeProps {
  label: string;
  percent: number | null;
  warnAt?: number;
  badAt?: number;
}

export function Gauge({ label, percent, warnAt = 75, badAt = 90 }: GaugeProps) {
  if (percent === null) {
    return (
      <span className="k-gauge">
        <span className="k-gauge-label">{label}</span>
        <Unknown why={`${label} not reported`} />
      </span>
    );
  }
  let level = "calm";
  if (percent >= badAt) {
    level = "hot";
  } else if (percent >= warnAt) {
    level = "warm";
  }
  return (
    <Meter.Root className="k-gauge" data-heat={level} value={Math.min(100, percent)} aria-label={label}>
      <span className="k-gauge-label">{label}</span>
      <Meter.Track className="k-meter-track">
        <Meter.Indicator className="k-meter-fill" />
      </Meter.Track>
      <span className="k-num">{Math.round(percent)}%</span>
    </Meter.Root>
  );
}
