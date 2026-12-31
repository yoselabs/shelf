import "../kit.css";
import type { Tone } from "../tone";

export interface Span {
  id: string;
  from: number;
  to: number;
  label: string;
  tone?: Tone | undefined;
  waiting?: boolean | undefined;
}

export interface TrackProps {
  label: string;
  from: number;
  to: number;
  spans: Span[];
  onPick?: ((id: string) => void) | undefined;
}

const share = (at: number, from: number, to: number): number => {
  const width = to - from;
  if (!(width > 0)) {
    return 0;
  }
  return Math.min(100, Math.max(0, ((at - from) / width) * 100));
};

export function Track({ label, from, to, spans, onPick }: TrackProps) {
  return (
    <section className="k-track" aria-label={label}>
      {spans.map((s) => {
        const left = share(s.from, from, to);
        const style = { left: `${left}%`, width: `${Math.max(0.5, share(s.to, from, to) - left)}%` };
        const data = { "data-tone": s.tone ?? "neutral", "data-waiting": s.waiting || undefined, title: s.label };
        return onPick ? (
          <button key={s.id} type="button" className="k-span" style={style} aria-label={s.label} onClick={() => onPick(s.id)} {...data} />
        ) : (
          <span key={s.id} className="k-span" style={style} role="img" aria-label={s.label} {...data} />
        );
      })}
    </section>
  );
}
