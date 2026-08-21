import { useEffect, useState } from 'react';

// Live UTC clock pill in the top bar. Ticks every second.
export function UtcClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);
  const stamp = formatUtc(now);
  return (
    <span className="ep-clock" title="UTC clock -- operators paste this into tickets">
      <span className="dot" />
      {stamp}
    </span>
  );
}

function formatUtc(d: Date): string {
  const p = (n: number) => n.toString().padStart(2, '0');
  return (
    `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())} ` +
    `${p(d.getUTCHours())}:${p(d.getUTCMinutes())}:${p(d.getUTCSeconds())} UTC`
  );
}
