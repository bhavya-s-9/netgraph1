"""Performance / scale tests.

Tests under this package run against a fixture-built 10K-node Neo4j
topology and assert latency SLOs (p95 / p99). They're slow + need
Neo4j running locally; they are NOT in the fast test lane.

Run with:  pytest tests/perf/ -m perf -q
"""
