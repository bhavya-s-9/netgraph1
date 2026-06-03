// Mutation builder. Emits the wire shape src/twin/whatif/mutations.py
// accepts — `{ kind, device?, link_a?, link_b?, metric?, ... }`. Only
// the fields relevant to the chosen `kind` show up. routing_mode
// pass-through honours Decision 2 (SR + FlexAlgo IN, 2026-06-01).

import { useState } from "react";

import type {
  MutationKind,
  MutationRequest,
  RoutingMode,
} from "../../lib/types";

interface Props {
  onSubmit: (mutations: MutationRequest[]) => Promise<void>;
  submitting: boolean;
}

const KINDS: { value: MutationKind; label: string }[] = [
  { value: "device_down", label: "Device down" },
  { value: "device_up", label: "Device up" },
  { value: "link_down", label: "Link down" },
  { value: "link_up", label: "Link up" },
  { value: "link_metric_change", label: "Link metric change" },
  { value: "site_down", label: "Site down" },
  { value: "add_link", label: "Add link" },
  { value: "link_upgrade", label: "Link upgrade" },
  { value: "service_provisioning", label: "Service provisioning" },
];

const ROUTING_MODES: { value: RoutingMode | ""; label: string }[] = [
  { value: "", label: "default (ISIS)" },
  { value: "isis", label: "ISIS" },
  { value: "sr_policy", label: "SR Policy" },
  { value: "flex_algo", label: "FlexAlgo" },
];

interface DraftState {
  kind: MutationKind;
  device: string;
  site: string;
  link_a: string;
  link_b: string;
  metric: string;
  new_bandwidth_gbps: string;
  service_src: string;
  service_dst: string;
  requested_bandwidth_gbps: string;
  sla_target_latency_ms: string;
  routing_mode: RoutingMode | "";
  flex_algo_id: string;
}

const EMPTY: DraftState = {
  kind: "link_down",
  device: "",
  site: "",
  link_a: "",
  link_b: "",
  metric: "",
  new_bandwidth_gbps: "",
  service_src: "",
  service_dst: "",
  requested_bandwidth_gbps: "",
  sla_target_latency_ms: "",
  routing_mode: "",
  flex_algo_id: "",
};

function safeNumber(s: string): number | undefined {
  if (!s.trim()) return undefined;
  const v = Number(s);
  return Number.isNaN(v) ? undefined : v;
}

function toRequest(d: DraftState): MutationRequest {
  const req: MutationRequest = { kind: d.kind };
  if (d.device.trim()) req.device = d.device.trim();
  if (d.site.trim()) req.site = d.site.trim();
  if (d.link_a.trim()) req.link_a = d.link_a.trim();
  if (d.link_b.trim()) req.link_b = d.link_b.trim();
  const metric = safeNumber(d.metric);
  if (metric !== undefined) req.metric = metric;
  const bw = safeNumber(d.new_bandwidth_gbps);
  if (bw !== undefined) req.new_bandwidth_gbps = bw;
  if (d.service_src.trim()) req.service_src = d.service_src.trim();
  if (d.service_dst.trim()) req.service_dst = d.service_dst.trim();
  const reqBw = safeNumber(d.requested_bandwidth_gbps);
  if (reqBw !== undefined) req.requested_bandwidth_gbps = reqBw;
  const latency = safeNumber(d.sla_target_latency_ms);
  if (latency !== undefined) req.sla_target_latency_ms = latency;
  if (d.routing_mode) req.routing_mode = d.routing_mode;
  const flexAlgo = safeNumber(d.flex_algo_id);
  if (flexAlgo !== undefined) req.flex_algo_id = flexAlgo;
  return req;
}

interface FieldDef {
  key: keyof DraftState;
  label: string;
  placeholder?: string;
  type?: "text" | "number";
}

const FIELDS_BY_KIND: Record<MutationKind, FieldDef[]> = {
  device_down: [{ key: "device", label: "device" }],
  device_up: [{ key: "device", label: "device" }],
  link_down: [
    { key: "link_a", label: "link_a (device)" },
    { key: "link_b", label: "link_b (device)" },
  ],
  link_up: [
    { key: "link_a", label: "link_a (device)" },
    { key: "link_b", label: "link_b (device)" },
  ],
  link_metric_change: [
    { key: "link_a", label: "link_a (device)" },
    { key: "link_b", label: "link_b (device)" },
    { key: "metric", label: "new metric", type: "number" },
  ],
  site_down: [{ key: "site", label: "site id" }],
  add_link: [
    { key: "link_a", label: "link_a (device)" },
    { key: "link_b", label: "link_b (device)" },
    { key: "new_bandwidth_gbps", label: "bandwidth gbps", type: "number" },
  ],
  link_upgrade: [
    { key: "link_a", label: "link_a (device)" },
    { key: "link_b", label: "link_b (device)" },
    { key: "new_bandwidth_gbps", label: "new bandwidth gbps", type: "number" },
  ],
  service_provisioning: [
    { key: "service_src", label: "service src" },
    { key: "service_dst", label: "service dst" },
    {
      key: "requested_bandwidth_gbps",
      label: "requested gbps",
      type: "number",
    },
    {
      key: "sla_target_latency_ms",
      label: "sla latency ms",
      type: "number",
    },
  ],
};

export default function MutationBuilder({ onSubmit, submitting }: Props) {
  const [draft, setDraft] = useState<DraftState>(EMPTY);
  const [staged, setStaged] = useState<MutationRequest[]>([]);

  const fields = FIELDS_BY_KIND[draft.kind];

  function stage() {
    setStaged((prev) => [...prev, toRequest(draft)]);
    setDraft({ ...EMPTY, kind: draft.kind });
  }

  function clearStaged(i: number) {
    setStaged((prev) => prev.filter((_, idx) => idx !== i));
  }

  function set<K extends keyof DraftState>(key: K, value: DraftState[K]) {
    setDraft((d) => ({ ...d, [key]: value }));
  }

  return (
    <section className="space-y-3">
      <h2 className="text-sm font-semibold">Mutation builder</h2>
      <div className="border border-bg-tertiary rounded p-3 space-y-2">
        <div className="flex flex-wrap gap-2 items-baseline text-xs">
          <label>
            kind{" "}
            <select
              value={draft.kind}
              onChange={(e) => set("kind", e.target.value as MutationKind)}
              className="bg-bg-secondary border border-bg-tertiary rounded px-2 py-1 ml-1"
            >
              {KINDS.map((k) => (
                <option key={k.value} value={k.value}>
                  {k.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            routing_mode{" "}
            <select
              value={draft.routing_mode}
              onChange={(e) =>
                set("routing_mode", e.target.value as RoutingMode | "")
              }
              className="bg-bg-secondary border border-bg-tertiary rounded px-2 py-1 ml-1"
            >
              {ROUTING_MODES.map((m) => (
                <option key={m.value || "default"} value={m.value}>
                  {m.label}
                </option>
              ))}
            </select>
          </label>
          {draft.routing_mode === "flex_algo" && (
            <label>
              flex_algo_id{" "}
              <input
                type="number"
                value={draft.flex_algo_id}
                onChange={(e) => set("flex_algo_id", e.target.value)}
                className="bg-bg-secondary border border-bg-tertiary rounded px-2 py-1 ml-1 w-20"
                placeholder="129"
              />
            </label>
          )}
        </div>
        <div className="grid grid-cols-2 gap-2 text-xs">
          {fields.map((f) => (
            <label key={f.key} className="flex flex-col">
              <span className="text-text-muted">{f.label}</span>
              <input
                type={f.type ?? "text"}
                value={draft[f.key] as string}
                onChange={(e) => set(f.key, e.target.value as never)}
                placeholder={f.placeholder}
                className="bg-bg-secondary border border-bg-tertiary rounded px-2 py-1 mt-1"
              />
            </label>
          ))}
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={stage}
            className="text-xs border border-bg-tertiary rounded px-3 py-1 hover:bg-bg-secondary"
          >
            Stage mutation
          </button>
        </div>
      </div>
      {staged.length > 0 && (
        <div className="border border-bg-tertiary rounded p-3 space-y-2">
          <div className="text-xs text-text-muted">
            {staged.length} mutation{staged.length === 1 ? "" : "s"} staged
          </div>
          <ul className="space-y-1">
            {staged.map((m, i) => (
              <li
                key={i}
                className="text-xs font-mono flex justify-between gap-2 border-b border-bg-tertiary pb-1"
              >
                <span>{JSON.stringify(m)}</span>
                <button
                  type="button"
                  onClick={() => clearStaged(i)}
                  className="text-text-muted hover:text-text-primary"
                >
                  ×
                </button>
              </li>
            ))}
          </ul>
          <button
            type="button"
            disabled={submitting}
            onClick={() => onSubmit(staged).then(() => setStaged([]))}
            className="text-xs border border-[var(--accent)] text-[var(--accent)] rounded px-3 py-1 hover:bg-[var(--accent)]/20 disabled:opacity-40"
          >
            {submitting ? "Evaluating…" : "Evaluate against twin"}
          </button>
        </div>
      )}
    </section>
  );
}
