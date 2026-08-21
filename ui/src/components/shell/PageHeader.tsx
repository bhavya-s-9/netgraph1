import { useEffect, useState } from 'react';

interface Props {
  crumb: string[];
  title: string;
  subtitle?: string;
  live?: boolean;
  right?: React.ReactNode;
}

export function PageHeader({ crumb, title, subtitle, live, right }: Props) {
  return (
    <div className="ng-pagehead">
      <div className="d-flex align-items-start">
        <div className="flex-grow-1 min-w-0">
          <nav aria-label="breadcrumb">
            <ol className="breadcrumb mb-1 small">
              {crumb.map((c, i) => (
                <li
                  key={i}
                  className={`breadcrumb-item${i === crumb.length - 1 ? ' active' : ''}`}
                  aria-current={i === crumb.length - 1 ? 'page' : undefined}
                >
                  {c}
                </li>
              ))}
            </ol>
          </nav>
          <h1>{title}</h1>
          {subtitle && <p className="subtitle">{subtitle}</p>}
        </div>
        <div className="d-flex gap-2 align-items-center">
          {live && <LivePill />}
          {right}
        </div>
      </div>
    </div>
  );
}

function LivePill() {
  const [tick, setTick] = useState(15);
  useEffect(() => {
    const id = window.setInterval(() => setTick((n) => (n <= 1 ? 15 : n - 1)), 1000);
    return () => window.clearInterval(id);
  }, []);
  return (
    <span
      className="badge rounded-pill text-bg-success"
      title="Auto-refresh every 15s"
    >
      ● LIVE · {tick}s
    </span>
  );
}
