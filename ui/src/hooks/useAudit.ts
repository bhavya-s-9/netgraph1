// Audit-chain loader. Iter 6 has the writer + verifier on the backend
// but the read endpoints (`GET /agents/audit/events`,
// `POST /agents/audit/verify`) land during Iter 7. Hook tries the live
// endpoint first and falls back to a deterministic fixture so the
// shell can be wired today.

import { useCallback, useEffect, useState } from "react";

import { agentsAPI } from "../lib/api";
import type { AuditEvent, ChainVerificationResult } from "../lib/types";

export interface AuditState {
  events: AuditEvent[];
  loading: boolean;
  error: Error | null;
  source: "live" | "fixture";
  verification: ChainVerificationResult | null;
  verifying: boolean;
  verify: () => Promise<void>;
  refresh: () => void;
}

const POLL_MS = 15_000;

function fixtureChain(): AuditEvent[] {
  const t0 = Date.now() - 8 * 60_000;
  const at = (off: number) => new Date(t0 + off).toISOString();
  const rows: Array<{
    event_type: string;
    agent: string | null;
    actor: string | null;
    situation_id: string | null;
    payload: Record<string, unknown>;
  }> = [
    {
      event_type: "SITUATION_NEW",
      agent: null,
      actor: "ingest",
      situation_id: "sit_FRA_001",
      payload: { headline: "interface_down" },
    },
    {
      event_type: "AGENT_STARTED",
      agent: "troubleshooting",
      actor: null,
      situation_id: "sit_FRA_001",
      payload: {},
    },
    {
      event_type: "DIAGNOSIS_EMITTED",
      agent: "troubleshooting",
      actor: null,
      situation_id: "sit_FRA_001",
      payload: { confidence: "HIGH" },
    },
    {
      event_type: "PLAN_PROPOSED",
      agent: "planning",
      actor: null,
      situation_id: "sit_FRA_001",
      payload: { intent: "traffic_failover" },
    },
    {
      event_type: "SAFETY_CHECK",
      agent: "planning",
      actor: null,
      situation_id: "sit_FRA_001",
      payload: { status: "OK" },
    },
    {
      event_type: "APPROVAL_REQUESTED",
      agent: "planning",
      actor: null,
      situation_id: "sit_FRA_001",
      payload: {},
    },
    {
      event_type: "HUMAN_APPROVAL",
      agent: null,
      actor: "operator-charu",
      situation_id: "sit_FRA_001",
      payload: { decision: "grant" },
    },
    {
      event_type: "NAPI_RENDERED",
      agent: "planning",
      actor: null,
      situation_id: "sit_FRA_001",
      payload: { vendor: "cisco_iosxr" },
    },
    {
      event_type: "NAPI_EXECUTED",
      agent: null,
      actor: "napi",
      situation_id: "sit_FRA_001",
      payload: { plan_id: "plan_sit_FRA_001_001" },
    },
    {
      event_type: "TWIN_RECONVERGED",
      agent: null,
      actor: "twin",
      situation_id: "sit_FRA_001",
      payload: { seconds: 47 },
    },
    {
      event_type: "SITUATION_CLOSED",
      agent: null,
      actor: "ingest",
      situation_id: "sit_FRA_001",
      payload: { resolution: "auto" },
    },
  ];
  return rows.map((row, i) => ({
    seq: i + 1,
    prev_hash: i === 0 ? "0".repeat(64) : `mock_hash_${i}`,
    this_hash: `mock_hash_${i + 1}`,
    recorded_at: at(i * 14_000),
    ...row,
  }));
}

export function useAudit(): AuditState {
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);
  const [source, setSource] = useState<"live" | "fixture">("fixture");
  const [verification, setVerification] = useState<ChainVerificationResult | null>(
    null,
  );
  const [verifying, setVerifying] = useState(false);
  const [tick, setTick] = useState(0);

  const refresh = useCallback(() => setTick((n) => n + 1), []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    agentsAPI
      .listAuditEvents({ limit: 500 })
      .then((rows) => {
        if (cancelled) return;
        setEvents(rows);
        setSource("live");
        setError(null);
      })
      .catch((e: Error) => {
        if (cancelled) return;
        // Expected until Iter 7 ships the read endpoint — fall through to
        // the fixture so the shell renders.
        setEvents(fixtureChain());
        setSource("fixture");
        setError(e);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [tick]);

  useEffect(() => {
    const id = window.setInterval(refresh, POLL_MS);
    return () => window.clearInterval(id);
  }, [refresh]);

  const verify = useCallback(async () => {
    setVerifying(true);
    try {
      const res = await agentsAPI.verifyAuditChain();
      setVerification(res);
    } catch (e) {
      // Network/backend error: leave verification null so the UI shows
      // "unknown" rather than implying the audit chain has a break.
      setError(e as Error);
    } finally {
      setVerifying(false);
    }
  }, [events.length]);

  return {
    events,
    loading,
    error,
    source,
    verification,
    verifying,
    verify,
    refresh,
  };
}
