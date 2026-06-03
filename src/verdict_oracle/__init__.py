"""Verdict Oracle process (port 8106 per ADR-0016; 8006 doc-canonical).

Receives VerdictTickets from sim, fetches diagnoses from Agents, compares,
writes verdict to audit and Situation. Trust-boundary isolated so the
agent process can never observe ground truth. Per
`docs_netgraph/05-verdict_oracle.md` + ADR-0013.
"""
