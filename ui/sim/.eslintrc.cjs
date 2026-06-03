// ESLint config for the Sim Console.
// Enforces docs_netgraph/00-implementation_plan.md:244 — "API client locked
// to /sim/* paths only (enforced via lint rule on ui/sim/src/lib/api.ts)".
//
// The rule prevents any string literal naming an operator-side backend
// (ingest/twin/napi/agents/oracle) from appearing in the sim bundle. This
// preserves the zero-cheat process boundary at build time, in addition to
// the runtime CORS rejection on those services.

/** @type {import("eslint").Linter.Config} */
module.exports = {
  root: true,
  parser: "@typescript-eslint/parser",
  parserOptions: { ecmaVersion: 2022, sourceType: "module", ecmaFeatures: { jsx: true } },
  plugins: ["@typescript-eslint"],
  extends: ["eslint:recommended", "plugin:@typescript-eslint/recommended"],
  env: { browser: true, es2022: true },
  ignorePatterns: ["dist", "node_modules", "*.cjs"],
  overrides: [
    {
      // Strict guardrails on the API client + WS client — the only two
      // files that originate cross-origin requests in this bundle.
      files: ["src/lib/api.ts", "src/lib/ws.ts", "src/lib/active_faults_store.ts"],
      rules: {
        // ESQuery regex inside a selector parses between `/.../`, so inner
        // slashes must be escaped (`\\/` in the .cjs string → `\/` at parse
        // time). One selector per pattern keeps this readable.
        "no-restricted-syntax": [
          "error",
          {
            selector: "Literal[value=/(localhost|127\\.0\\.0\\.1):800[2-6]/]",
            message: "Sim Console must not reference operator-side ports (8002-8006). Only sim port 8001 is allowed. See docs_netgraph/01-simulation_logic.md zero-cheat boundary.",
          },
          {
            selector: "Literal[value=/INGEST_BASE|TWIN_BASE|NAPI_BASE|AGENTS_BASE|ORACLE_BASE/]",
            message: "Sim Console must not reference operator-side base-URL constants. Use SIM_BASE only.",
          },
          {
            selector: "Literal[value=/\\/ingest\\//]",
            message: "Sim Console must not call /ingest/* paths.",
          },
          {
            selector: "Literal[value=/\\/twin\\//]",
            message: "Sim Console must not call /twin/* paths.",
          },
          {
            selector: "Literal[value=/\\/napi\\//]",
            message: "Sim Console must not call /napi/* paths.",
          },
          {
            selector: "Literal[value=/\\/agents\\//]",
            message: "Sim Console must not call /agents/* paths.",
          },
          {
            selector: "Literal[value=/\\/verdict\\/oracle\\//]",
            message: "Sim Console must not call /verdict/oracle/* paths.",
          },
        ],
      },
    },
  ],
  rules: {
    "@typescript-eslint/no-unused-vars": ["warn", { argsIgnorePattern: "^_", varsIgnorePattern: "^_" }],
  },
};
