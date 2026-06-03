"""Network Action API process.

Renders intents into vendor CLI, validates via sim grader, executes through
the driver abstraction, polls twin for convergence, persists snapshots, and
serves TMF-640. Per `docs_netgraph/05-intent_catalogue.md`.
"""
