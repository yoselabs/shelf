const stepped = (m, now) => (m.sample.frozen ? 0 : Math.max(0, now - m.received));

export function createElapsedClock({ now = () => performance.now() } = {}) {
  const measurements = new Map();
  const live = (m) => stepped(m, now());
  return {
    receive(sample) {
      if (!sample) return;
      const previous = measurements.get(sample.execution);
      if (previous && (sample.number <= previous.sample.number || previous.sample.frozen)) return;
      const at = now();
      let elapsed = sample.elapsed_ms;
      let quiet = sample.quiet_ms;
      if (previous && !sample.frozen) {
        elapsed = Math.max(elapsed, previous.elapsed + stepped(previous, at));
        const command = sample.quiet_ms === null ? null : sample.elapsed_ms - sample.quiet_ms;
        const earlier = previous.sample.quiet_ms === null ? null : previous.sample.elapsed_ms - previous.sample.quiet_ms;
        if (quiet !== null && previous.quiet !== null && earlier !== null && command <= earlier) {
          quiet = Math.max(quiet, previous.quiet + stepped(previous, at));
        }
      }
      measurements.set(sample.execution, { sample, received: at, elapsed, quiet });
    },
    elapsed(execution) {
      const m = measurements.get(execution);
      return m ? m.elapsed + live(m) : null;
    },
    quiet(execution) {
      const m = measurements.get(execution);
      return m?.quiet == null ? null : m.quiet + live(m);
    },
  };
}
