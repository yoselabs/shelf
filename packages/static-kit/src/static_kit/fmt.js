const pad2 = (n) => String(n).padStart(2, "0");

export function fmtDur(ms) {
  if (ms < 1000) return `${ms}ms`;
  if (ms < 7000) return `${(ms / 1000).toFixed(1)}s`;
  if (ms < 60_000) return `${Math.floor(ms / 1000)}s`;
  const whole = Math.floor(ms / 1000);
  return `${Math.floor(whole / 60)}m${pad2(whole % 60)}s`;
}

export function fmtSpan(seconds) {
  const whole = Math.max(Math.trunc(seconds), 0);
  const days = Math.floor(whole / 86_400);
  const hours = Math.floor((whole % 86_400) / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  if (days) return `${days}d${hours}h`;
  if (hours) return `${hours}h${pad2(minutes)}m`;
  return `${minutes}m`;
}

function roundHalfEven(x) {
  const floor = Math.floor(x);
  const diff = x - floor;
  if (diff === 0.5) return floor % 2 === 0 ? floor : floor + 1;
  return Math.round(x);
}

export function humanCount(n) {
  const sign = n < 0 ? "-" : "";
  const mag = Math.abs(n);
  const thousands = roundHalfEven(mag / 1e3);
  if (mag >= 1e6 || thousands >= 1000) return `${sign}${(mag / 1e6).toFixed(1)}M`;
  if (mag >= 1e3) return `${sign}${thousands}k`;
  return `${sign}${Math.trunc(mag)}`;
}
