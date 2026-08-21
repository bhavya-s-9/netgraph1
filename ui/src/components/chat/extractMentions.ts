// Fallback mentions extractor — parses Markdown for POP codes, hostnames,
// link IDs, service IDs, customer IDs. Used only when the server-side
// AgentResponse.mentions field is missing/empty (older orchestrator, cached
// discussion turns without mentions, or an error path).
//
// Server extraction is the source of truth; this is best-effort for UX.

import type { AgentMentions, PathOption } from '../../lib/api';

// Known 3-letter POP codes from data/sites_v2.yaml. Kept in the client so
// we don't over-match arbitrary 3-letter words like "the", "and", "why".
const KNOWN_POPS: ReadonlySet<string> = new Set([
  // Tier-1
  'PAR', 'LON', 'FRA', 'AMS', 'MAD', 'MAR', 'NYC', 'SFO', 'LAX', 'HKG', 'TYO', 'SIN',
  // Tier-2 (subset — safe additions)
  'BRU', 'ZUR', 'MIL', 'MUN', 'DUB', 'VIE', 'WAW', 'HAM', 'BAR', 'LIS',
  'ROM', 'MAN', 'LYS', 'HEL', 'CMN', 'LOS', 'NBO', 'RUH', 'TLV', 'DOH',
  'BLR', 'SYD', 'BOG', 'MEX', 'EZE', 'STO', 'CPH', 'PRG', 'ATH', 'IST',
  'CAI', 'JNB', 'DUR', 'ACC', 'DKR', 'CHI', 'MIA', 'ATL', 'SEA', 'DEN',
  'YUL', 'YYZ', 'SAO', 'RIO', 'LIM', 'SCL', 'PTY', 'GRU', 'MUM', 'DEL',
  'BKK', 'KUL', 'JKT', 'MNL', 'ICN', 'PVG', 'PEK',
]);

const _POP_RE = /\b([A-Z]{3})\b/g;
// Hostnames look like PAR-P-01, LON-PE_VPN-03, FRA-CE-05.
const _HOST_RE = /\b([A-Z]{3}-[A-Z_]+-\d+[A-Za-z]?)\b/g;
// Link IDs: L-042, L-1234 (loose match — anything L- followed by digits).
const _LINK_RE = /\b(L-\d{2,6})\b/g;
// Service ids: svc-1234, service-1234
const _SVC_RE = /\b(svc-[a-z0-9]+|service-[a-z0-9]+)\b/gi;
// Customer ids: cust-001
const _CUST_RE = /\b(cust-[a-z0-9]+)\b/gi;

function collect(re: RegExp, src: string, group = 1): string[] {
  const out = new Set<string>();
  let m: RegExpExecArray | null;
  const g = new RegExp(re.source, re.flags.includes('g') ? re.flags : `${re.flags}g`);
  while ((m = g.exec(src)) !== null) out.add(m[group]);
  return [...out];
}

export function extractMentionsFromMarkdown(md: string): AgentMentions {
  if (!md) return empty();
  const pops = collect(_POP_RE, md, 1).filter((p) => KNOWN_POPS.has(p));
  const devices = collect(_HOST_RE, md, 1);
  const link_ids = collect(_LINK_RE, md, 1);
  const service_ids = collect(_SVC_RE, md, 1);
  const customer_ids = collect(_CUST_RE, md, 1);
  // Fold device POP-prefix into pops so a device-only mention still lights up its city.
  const popSet = new Set(pops);
  for (const d of devices) {
    const prefix = d.split('-')[0];
    if (prefix && KNOWN_POPS.has(prefix)) popSet.add(prefix);
  }
  return {
    pops: [...popSet].sort(),
    devices: devices.sort(),
    link_ids: link_ids.sort(),
    service_ids: service_ids.sort(),
    customer_ids: customer_ids.sort(),
  };
}

export function empty(): AgentMentions {
  return { pops: [], devices: [], link_ids: [], service_ids: [], customer_ids: [] };
}

export function isEmpty(m: AgentMentions): boolean {
  return (
    m.pops.length + m.devices.length + m.link_ids.length +
    m.service_ids.length + m.customer_ids.length
  ) === 0;
}

// Resolver used by ChatPanel — prefer the server-side mentions if present,
// otherwise fall back to a client-side parse of the Markdown so the button
// still appears when it usefully can.
export function resolveMentions(
  serverMentions: AgentMentions | undefined,
  markdown: string,
): AgentMentions | null {
  if (serverMentions && !isEmpty(serverMentions)) return serverMentions;
  const derived = extractMentionsFromMarkdown(markdown);
  return isEmpty(derived) ? null : derived;
}

// Fallback path parser — mines lines that look like:
//   "**Path 1**: PAR → AMS → FRA, 12.4 ms, 40 Gbps"
//   "Path 2 (chosen): PAR -> BRU -> FRA — 15.1 ms, 20 Gbps"
//   "- **Path 3**: PAR-ZUR-MUN-FRA · 22.7ms · 10G"
// Loose on separators. Only picks up 3-letter POP tokens.
const _PATH_LINE_RE = /^[\s\-*>]*(?:\*\*)?\s*(Path\s+\d+|Chosen(?:\s+path)?|Option\s+\w+)[^\n]*/gim;
const _NUM_MS_RE = /([\d.]+)\s*ms/i;
const _NUM_BW_RE = /([\d.]+)\s*(?:Gbps|G\b)/i;
const _CHOSEN_HINT_RE = /(\bchosen\b|\brecommended\b|\bfeasible\b|\bwinner\b|\bpicked\b|✅|🏆)/i;
// Arrow-separated POP chains: `PAR → AMS → FRA` / `PAR -> AMS -> FRA` /
// `PAR-AMS-FRA`. We only consider the segment AFTER the first `:` or `—`.
function extractPopChain(line: string): string[] {
  // Prefer the substring after `:` / `-` / `—` so "Path 1:" isn't parsed.
  const after = line.split(/[:—–\-]/).slice(1).join('-') || line;
  const chain: string[] = [];
  const tokens = after.split(/[\s→>→↦→➔⇒·|]+/);
  for (const t of tokens) {
    const clean = t.replace(/[^A-Za-z]/g, '').toUpperCase();
    if (clean.length === 3 && /^[A-Z]{3}$/.test(clean)) {
      if (chain.length === 0 || chain[chain.length - 1] !== clean) {
        chain.push(clean);
      }
    }
  }
  return chain;
}

export function extractPathOptionsFromMarkdown(md: string): PathOption[] {
  if (!md) return [];
  const out: PathOption[] = [];
  const lines = md.split('\n');
  let index = 0;
  for (const raw of lines) {
    if (!_PATH_LINE_RE.test(raw)) {
      _PATH_LINE_RE.lastIndex = 0;
      continue;
    }
    _PATH_LINE_RE.lastIndex = 0;
    const pops = extractPopChain(raw);
    if (pops.length < 2) continue;
    const ms = _NUM_MS_RE.exec(raw);
    const bw = _NUM_BW_RE.exec(raw);
    const chosen = _CHOSEN_HINT_RE.test(raw);
    out.push({
      label: (raw.match(/(Path\s+\d+|Chosen(?:\s+path)?|Option\s+\w+)/i)?.[1] ?? `Path ${index + 1}`),
      nodes: [],
      pops,
      link_ids: [],
      total_latency_ms: ms ? Number(ms[1]) : null,
      bottleneck_gbps: bw ? Number(bw[1]) : null,
      hop_count: Math.max(0, pops.length - 1),
      feasible: chosen ? true : null,
      chosen,
      carriers: [],
    });
    index += 1;
  }
  // Cap at 5, mirror server extractor.
  return out.slice(0, 5);
}

export function resolvePathOptions(
  serverPaths: PathOption[] | undefined,
  markdown: string,
): PathOption[] {
  if (serverPaths && serverPaths.length > 0) return serverPaths;
  return extractPathOptionsFromMarkdown(markdown);
}
