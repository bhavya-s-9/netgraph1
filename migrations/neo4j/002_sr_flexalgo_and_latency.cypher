// NetGraph Neo4j schema additions for SR Policy + FlexAlgo + per-link latency.
// Per docs_netgraph/00-iteration_status.md "Cross-iter — SR/FlexAlgo retrofit" (2026-06-01)
// + Decision 2 (SR Policy + FlexAlgo IN scope, 2026-06-01).
//
// Schema-only. Generator backfills :CONNECTED_TO.latency_ms / sr_policy_id /
// flex_algo_id; topology builder creates :SR_POLICY nodes.
//
// References:
//   - RFC 8402 (Segment Routing architecture)
//   - RFC 9256 (Segment Routing Policy architecture)
//   - RFC 9350 (IGP Flexible Algorithm)

// ----------------------------------------------------------------------------
// SR_POLICY node label — represents a configured SR policy instance.
//
// Properties:
//   id            STRING  — globally unique policy identifier
//   name          STRING  — operator-visible name
//   type          STRING  — 'sr-mpls' | 'srv6'
//   color         INTEGER — RFC 9256 §2.1 color (matches steering BGP color community)
//   endpoint      STRING  — hostname of the policy endpoint device
//   headend       STRING  — hostname of the policy headend device
//   binding_sid   INTEGER — binding SID for the policy (optional, nullable)
//   tenant_id     STRING  — tenant scope
//   created_at    DATETIME
// ----------------------------------------------------------------------------

CREATE CONSTRAINT sr_policy_id IF NOT EXISTS
  FOR (p:SR_POLICY) REQUIRE p.id IS UNIQUE;

CREATE INDEX sr_policy_tenant IF NOT EXISTS
  FOR (p:SR_POLICY) ON (p.tenant_id);

CREATE INDEX sr_policy_endpoint IF NOT EXISTS
  FOR (p:SR_POLICY) ON (p.endpoint);

CREATE INDEX sr_policy_headend IF NOT EXISTS
  FOR (p:SR_POLICY) ON (p.headend);

CREATE INDEX sr_policy_color IF NOT EXISTS
  FOR (p:SR_POLICY) ON (p.color);

// ----------------------------------------------------------------------------
// HAS_SEGMENT relationship — SR policy → ordered segment list (Node-SID model).
//
// SR policies are explicit hop-by-hop paths expressed as a SID stack. In v1
// we model Node-SIDs only (each segment points at a Device). Adjacency-SIDs
// (which would point at a specific :CONNECTED_TO edge) are deferred; the
// `sr_policy_id` edge property on :CONNECTED_TO captures membership in a
// computed path.
//
// Properties on HAS_SEGMENT:
//   segment_index INTEGER — 0-based position in the SID stack
//   sid           INTEGER — the SID value pushed for this segment
// ----------------------------------------------------------------------------

CREATE INDEX sr_segment_order IF NOT EXISTS
  FOR ()-[r:HAS_SEGMENT]-() ON (r.segment_index);

// ----------------------------------------------------------------------------
// :CONNECTED_TO new edge properties — additive, no schema migration of
// existing edges needed (Neo4j is schemaless on relationship properties).
// Generator backfills on next topology rebuild:
//
//   latency_ms       FLOAT    — one-way propagation latency (great-circle / 200 km·ms⁻¹)
//   sr_policy_id     STRING   — nullable; id of the SR_POLICY this edge belongs to
//   flex_algo_id     INTEGER  — 128 (default) | 129 (low-latency) | 130 (low-loss)
//                              per RFC 9350 §6 (range 128-255 user-defined)
//   provisioning_class STRING — derived: 'bottleneck' | 'healthy' | 'over_provisioned'
//
// Indexes for the new edge properties so :CONNECTED_TO query planner can use them.
// ----------------------------------------------------------------------------

CREATE INDEX connected_latency IF NOT EXISTS
  FOR ()-[r:CONNECTED_TO]-() ON (r.latency_ms);

CREATE INDEX connected_sr_policy IF NOT EXISTS
  FOR ()-[r:CONNECTED_TO]-() ON (r.sr_policy_id);

CREATE INDEX connected_flex_algo IF NOT EXISTS
  FOR ()-[r:CONNECTED_TO]-() ON (r.flex_algo_id);

CREATE INDEX connected_provisioning IF NOT EXISTS
  FOR ()-[r:CONNECTED_TO]-() ON (r.provisioning_class);
