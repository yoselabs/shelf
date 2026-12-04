// Human strings for durations, spans and counts. The twin of the Python `timefmt` package: the same rules, checked against the same
// golden table (timefmt/tests/golden/fmt_dur.json) and the same examples (timefmt's spans_and_counts.feature).
const pad2 = (n) => String(n).padStart(2, "0");

// Integer milliseconds: "250ms", "1.5s" below 7 s, "12s", "1m05s" (minutes do not roll into hours).
export function fmtDur(ms) {
  if (ms < 1000) return `${ms}ms`;
  if (ms < 7000) return `${(ms / 1000).toFixed(1)}s`;
  if (ms < 60000) return `${Math.floor(ms / 1000)}s`;
  const whole = Math.floor(ms / 1000);
  return `${Math.floor(whole / 60)}m${pad2(whole % 60)}s`;
}

// Seconds, coarsely: "2d5h", "3h07m", "12m"; negative reads as "0m".
export function fmtSpan(seconds) {
  const whole = Math.max(Math.trunc(seconds), 0);
  const days = Math.floor(whole / 86400);
  const hours = Math.floor((whole % 86400) / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  if (days) return `${days}d${hours}h`;
  if (hours) return `${hours}h${pad2(minutes)}m`;
  return `${minutes}m`;
}

// Python's round() takes a half to the even neighbour (2500 -> 2k, 1500 -> 2k); so does this.
function roundHalfEven(x) {
  const floor = Math.floor(x);
  const diff = x - floor;
  if (diff === 0.5) return floor % 2 === 0 ? floor : floor + 1;
  return Math.round(x);
}

// A count by magnitude: "950", "12k", "1.5M"; a negative keeps its sign.
export function humanCount(n) {
  const sign = n < 0 ? "-" : "";
  const mag = Math.abs(n);
  const thousands = roundHalfEven(mag / 1e3);
  if (mag >= 1e6 || thousands >= 1000) return `${sign}${(mag / 1e6).toFixed(1)}M`;
  if (mag >= 1e3) return `${sign}${thousands}k`;
  return `${sign}${Math.trunc(mag)}`;
}
