// Pattern recognisers for turning backticked strings in agent Markdown
// into clickable entity chips.
//
// Only run against the TEXT of an inline `<code>` node so we don't touch
// code blocks (```) or regular prose.

import type { EntityKind } from './EntityContext';

// Real ID shapes seen in agent responses:
//   customer:  cust-001 · cust-bg-00136
//   service:   svc-000042 · svc-000138
//   pop:       PAR · FRA · LON · etc. (3 uppercase letters, whitelisted below)
//   device:    PAR-P-04 · FRA-PE_VPN-01 · BOM-CE-03
//   link:      PAR-P-04--FRA-P-02--backbone--00001
//   incident:  INC-05000 · INC-05003
//   change:    CHG-1F2A3B4C5D
//
// Order matters — try longer patterns first (link before device before pop).

const KNOWN_POPS: ReadonlySet<string> = new Set([
  'PAR','LON','FRA','AMS','MAD','MIL','MUN','BRU','LIS','ZUR','DUB','MAN',
  'LYS','MAR','STO','CPH','HEL','WAW','PRG','VIE','ATH','IST','HAM','BAR',
  'ROM','NYC','CHI','MIA','LAX','SFO','SEA','DEN','ATL','YYZ','YUL','MTL',
  'SAO','RIO','MEX','BOG','EZE','TYO','HKG','SIN','SYD','BLR','BOM','DEL',
  'BKK','KUL','JKT','MNL','ICN','PVG','PEK','CAI','JNB','DUR','LOS','NBO',
  'CMN','RUH','DOH','TLV','SEL','DXB','OSA','SHA',
]);

const _LINK_RE = /^[A-Z0-9_]+-[A-Z0-9_]+-\d+--[A-Z0-9_]+-[A-Z0-9_]+-\d+--[a-z_]+--\d+$/i;
const _DEVICE_RE = /^([A-Z]{3})-[A-Z_]+-\d+[A-Za-z]?$/;
const _POP_RE = /^([A-Z]{3})$/;
const _CUSTOMER_RE = /^cust-[a-z0-9-]+$/i;
const _SERVICE_RE = /^svc-[a-z0-9-]+$/i;
const _INC_RE = /^INC-\d+$/;
const _CHG_RE = /^CHG-[A-F0-9]+$/i;

export type CategoryKind =
  | 'Routing' | 'Hardware' | 'Optical' | 'BGP' | 'Interface'
  | 'MPLS' | 'BFD' | 'ISIS' | 'OSPF' | 'LDP'
  | 'CPU' | 'Memory' | 'Temperature' | 'Power' | 'Fan'
  | 'Alarms' | 'Faults' | 'Environmental';

const KNOWN_CATEGORIES: ReadonlySet<string> = new Set([
  'Routing', 'Hardware', 'Optical', 'BGP', 'Interface',
  'MPLS', 'BFD', 'ISIS', 'OSPF', 'LDP',
  'CPU', 'Memory', 'Temperature', 'Power', 'Fan',
  'Alarms', 'Faults', 'Environmental',
]);

export interface LinkifiedRef {
  kind: EntityKind;
  id: string;
}

export interface CategoryRef {
  kind: 'category';
  category: string;
}

// Try to classify a backticked string. Returns null if it doesn't look like
// any known entity — the code element then renders as regular <code>.
export function classifyToken(raw: string): LinkifiedRef | CategoryRef | null {
  const s = raw.trim();
  if (!s) return null;
  // Link first — most specific format (contains `--`).
  if (_LINK_RE.test(s)) return { kind: 'link', id: s };
  // Device — 3-letter POP prefix + role + number.
  if (_DEVICE_RE.test(s)) {
    const m = s.match(_DEVICE_RE);
    if (m && KNOWN_POPS.has(m[1])) return { kind: 'device', id: s };
  }
  // POP — bare 3-letter uppercase whitelisted.
  if (_POP_RE.test(s) && KNOWN_POPS.has(s)) return { kind: 'pop', id: s };
  if (_CUSTOMER_RE.test(s)) return { kind: 'customer', id: s.toLowerCase() };
  if (_SERVICE_RE.test(s)) return { kind: 'service', id: s.toLowerCase() };
  if (_INC_RE.test(s)) return { kind: 'incident', id: s.toUpperCase() };
  if (_CHG_RE.test(s)) return { kind: 'change', id: s.toUpperCase() };
  // Category (event category / fault type) — clicking fires a filtered prompt.
  if (KNOWN_CATEGORIES.has(s)) return { kind: 'category', category: s };
  return null;
}

export function categoryPrompt(category: string): string {
  // Map category → a follow-up question the operator would ask.
  const c = category.toLowerCase();
  if (['routing', 'bgp', 'isis', 'ospf', 'ldp'].includes(c)) {
    return `Show me the routing / adjacency events firing right now (BGP, ISIS, OSPF, LDP).`;
  }
  if (['hardware', 'cpu', 'memory', 'temperature', 'power', 'fan', 'environmental'].includes(c)) {
    return `Show me the hardware alarms firing right now (CPU, memory, temperature, power, fan).`;
  }
  if (c === 'optical') {
    return `Show me the optical alarms firing right now (low RX power, laser fault, high temp).`;
  }
  if (c === 'interface' || c === 'mpls' || c === 'bfd') {
    return `Show me the ${category} events firing right now.`;
  }
  return `Show me the ${category} events firing right now.`;
}
