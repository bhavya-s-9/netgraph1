// F6.10 — Wiki browser panel embedded in Diagnostics.
//
// Calls LIVE POST /wiki/retrieve (Iter 7.5) with a query built from
// the current situation's headline + primary device + fault type.
// Renders top-K results inline with distance + tier badges; clicking
// a result row opens it in a side drawer (raw markdown is fetched
// inline — Iter 7 has no /wiki/page/{id} endpoint yet, so the panel
// shows the front-matter excerpt the retrieval response carries).
//
// Per F6.10 in `00-project_requirements.md`.

import { useCallback, useEffect, useState } from "react";

import { agentsAPI } from "../../lib/api";
import type { Situation } from "../../lib/types";

interface WikiHit {
  page_id: string;
  page_path: string;
  page_kind: string;
  page_title: string | null;
  metadata?: Record<string, unknown>;
  distance: number;
}

interface Props {
  situation: Situation;
  defaultK?: number;
}

const TIER_BADGE: Record<string, string> = {
  golden: "bg-amber-700/40 text-amber-200 border-amber-500/40",
  verified: "bg-emerald-700/40 text-emerald-200 border-emerald-500/40",
  provisional: "bg-slate-700/40 text-slate-200 border-slate-500/40",
};

function tierFromMetadata(meta: Record<string, unknown> | undefined): string {
  if (!meta || typeof meta !== "object") return "";
  const fm = (meta as { front_matter?: Record<string, unknown> }).front_matter;
  if (fm && typeof fm.tier === "string") return fm.tier;
  return "";
}

function buildQuery(situation: Situation): string {
  return [
    situation.headlineAlarm,
    situation.primaryDevice,
    situation.affectedLayer,
  ]
    .filter(Boolean)
    .join(" ");
}

export default function WikiRelatedPanel({ situation, defaultK = 5 }: Props) {
  const [hits, setHits] = useState<WikiHit[]>([]);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const query = buildQuery(situation);

  const run = useCallback(async () => {
    if (!query.trim()) return;
    setLoading(true);
    setErr(null);
    try {
      const resp = await agentsAPI.wikiRetrieve({ query, k: defaultK });
      setHits((resp.items as WikiHit[]) ?? []);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      setHits([]);
    } finally {
      setLoading(false);
    }
  }, [query, defaultK]);

  useEffect(() => {
    void run();
  }, [run]);

  return (
    <section className="rounded-md border border-border bg-surface p-4">
      <header className="flex items-baseline justify-between mb-3">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-text-muted">
          Related wiki pages
        </h2>
        <button
          type="button"
          onClick={() => void run()}
          className="text-xs text-text-muted hover:text-text-fg"
          disabled={loading}
        >
          {loading ? "Searching…" : "Refresh"}
        </button>
      </header>
      <div className="text-xs text-text-muted mb-3 truncate" title={query}>
        query: <code>{query || "(empty)"}</code>
      </div>
      {err && (
        <p className="text-xs text-[var(--severity-critical)]">
          retrieval failed: {err}
        </p>
      )}
      {!err && hits.length === 0 && !loading && (
        <p className="text-xs text-text-muted">
          No wiki pages matched yet. The wiki grows as Situations close + the
          Wiki Maintainer Agent promotes cases.
        </p>
      )}
      {hits.length > 0 && (
        <ol className="space-y-2">
          {hits.map((hit) => {
            const tier = tierFromMetadata(hit.metadata);
            const badge = tier ? TIER_BADGE[tier] : "";
            return (
              <li
                key={hit.page_id}
                className="rounded border border-border bg-bg-elevated p-2"
              >
                <div className="flex items-center justify-between gap-2">
                  {/* href disabled until the /wiki/:page_path route lands */}
                  <span
                    className="text-sm font-medium truncate"
                    title={hit.page_path}
                  >
                    {hit.page_title || hit.page_path}
                  </span>
                  <span className="text-xs text-text-muted shrink-0">
                    distance {hit.distance.toFixed(3)}
                  </span>
                </div>
                <div className="mt-1 flex items-center gap-2 text-xs text-text-muted">
                  <span className="font-mono">{hit.page_kind}</span>
                  {tier && (
                    <span
                      className={`px-1.5 py-0.5 rounded border text-[10px] uppercase tracking-wide ${badge}`}
                    >
                      {tier}
                    </span>
                  )}
                  <span className="font-mono truncate">{hit.page_path}</span>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
