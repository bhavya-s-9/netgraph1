// Post-build guardrail. Greps the produced bundle for any string that
// would indicate a call to an operator-side backend (ingest 8002, twin 8003,
// napi 8004, agents 8005, oracle 8106 per ports.md). Exits non-zero if any
// hit is found.
//
// Implements docs_netgraph/00-implementation_plan.md:252 — "Bundle analyzer
// confirms no calls to ingest/twin/napi/agents from sim bundle".
//
// Run via `npm run check:bundle` after `npm run build`.

import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

// Resolve `ui/sim/` regardless of platform — Windows paths with spaces would
// be percent-encoded by `URL.pathname`, breaking `fs` calls. fileURLToPath
// gives us the actual filesystem path.
const SCRIPT_DIR = dirname(fileURLToPath(import.meta.url)); // ui/sim/scripts/
const DIST = join(SCRIPT_DIR, "..", "dist");

const FORBIDDEN = [
  /127\.0\.0\.1:800[2-6]/,
  /localhost:800[2-6]/,
  /\bINGEST_BASE\b/,
  /\bTWIN_BASE\b/,
  /\bNAPI_BASE\b/,
  /\bAGENTS_BASE\b/,
  /\bORACLE_BASE\b/,
  /\/ingest\//,
  /\/twin\//,
  /\/napi\//,
  /\/agents\//,
  /\/verdict\/oracle\//,
];

function walk(dir) {
  const out = [];
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    const st = statSync(full);
    if (st.isDirectory()) out.push(...walk(full));
    else if (/\.(js|css|html)$/.test(entry)) out.push(full);
  }
  return out;
}

let failed = false;
try {
  const files = walk(DIST);
  for (const f of files) {
    const txt = readFileSync(f, "utf8");
    for (const pat of FORBIDDEN) {
      if (pat.test(txt)) {
        console.error(`✗ ${f}: matched ${pat}`);
        failed = true;
      }
    }
  }
} catch (e) {
  console.error("check:bundle failed —", e.message);
  console.error("did you run `npm run build` first?");
  process.exit(2);
}

if (failed) {
  console.error("Sim bundle leaks operator-side references. Fix before merging.");
  process.exit(1);
}
console.log("✓ sim bundle contains no operator-side references");
