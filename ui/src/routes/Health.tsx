import { useEffect, useState } from "react";

import { BASE, getHealth } from "@/lib/api";

interface Row {
  name: string;
  status: string;
  err?: string;
}

export default function Health() {
  const [rows, setRows] = useState<Row[]>([]);

  useEffect(() => {
    let cancel = false;
    async function poll() {
      const services: (keyof typeof BASE)[] = [
        "sim",
        "ingest",
        "twin",
        "napi",
        "agents",
        "verdict",
      ];
      const next: Row[] = [];
      for (const name of services) {
        try {
          const r = await getHealth(name);
          next.push({ name, status: r.status });
        } catch (e) {
          next.push({ name, status: "unreachable", err: e instanceof Error ? e.message : String(e) });
        }
      }
      if (!cancel) setRows(next);
    }
    poll();
    const id = window.setInterval(poll, 5000);
    return () => {
      cancel = true;
      window.clearInterval(id);
    };
  }, []);

  return (
    <div>
      <h1 className="text-2xl font-semibold mb-2">Health</h1>
      <p className="text-text-muted mb-4">Polled every 5s.</p>
      <table className="text-sm">
        <thead>
          <tr>
            <th className="text-left pr-6">Service</th>
            <th className="text-left">Status</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.name}>
              <td className="pr-6">{r.name}</td>
              <td>
                <span
                  style={{
                    color: r.status === "healthy"
                      ? "var(--status-ok)"
                      : "var(--severity-critical)",
                  }}
                >
                  {r.status}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
