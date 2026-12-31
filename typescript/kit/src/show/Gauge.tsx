import { Meter } from "@base-ui/react/meter";
import "../kit.css";
import { Unknown } from "./Status";

export interface GaugeProps {
  label: string;
  percent: number | null;
  warnAt?: number;
  badAt?: number;
}

const levelOf = (percent: number, warnAt: number, badAt: number): "calm" | "warm" | "hot" => {
  if (percent >= badAt) {
    return "hot";
  }
  return percent >= warnAt ? "warm" : "calm";
};

export function Gauge({ label, percent, warnAt = 75, badAt = 90 }: GaugeProps) {
  if (percent === null || !Number.isFinite(percent)) {
    return (
      <span className="k-gauge">
        <span className="k-gauge-label">{label}</span>
        <span />
        <Unknown why={`${label} not reported`} />
      </span>
    );
  }
  const shown = `${Math.round(percent)}%`;
  return (
    <Meter.Root
      className="k-gauge"
      data-heat={levelOf(percent, warnAt, badAt)}
      value={Math.max(0, Math.min(100, percent))}
      aria-label={label}
      getAriaValueText={() => shown}
    >
      <span className="k-gauge-label">{label}</span>
      <Meter.Track className="k-meter-track">
        <Meter.Indicator className="k-meter-fill" />
      </Meter.Track>
      <span className="k-gauge-value">{shown}</span>
    </Meter.Root>
  );
}
