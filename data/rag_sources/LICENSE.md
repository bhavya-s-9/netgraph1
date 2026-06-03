# RAG Corpus License Disposition

| Source category | License | Disposition |
|---|---|---|
| IETF RFCs (paraphrased summaries) | IETF Trust License | Permitted: paraphrasing for operational reference |
| Vendor docs (paraphrased operator notes) | Per-vendor (not copied verbatim) | Operator-authored summaries; original docs at vendor URLs |
| Internal SOPs | Project-internal | Owned content |
| CVE advisories (quoted from NVD) | Public domain (US) | Quoted with attribution to NVD URL |
| Runbooks | Project-internal | Authored content |

No proprietary vendor documentation is copied verbatim. Operator-authored paraphrased summaries link to original vendor docs.

License audit script: `python scripts/audit_rag_licenses.py` runs on every ingest.
