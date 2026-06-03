import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { visualizer } from "rollup-plugin-visualizer";
import { fileURLToPath, URL } from "node:url";

// Sim Console — port 3001 per docs_netgraph/08-design_plan.md § Sim Console.
// Talks only to the sim backend (8001). Zero-cheat boundary enforced via CORS
// per docs_netgraph/03-transport_contracts.md and statically via the ESLint
// rule on lib/api.ts + the post-build grep in scripts/check_sim_bundle.mjs.
//
// ESM note: `__dirname` does not exist in a `"type": "module"` package, so the
// `@` alias is resolved via `import.meta.url` instead.
export default defineConfig({
  plugins: [
    react(),
    visualizer({
      filename: "dist/bundle-report.html",
      template: "treemap",
      gzipSize: true,
    }),
  ],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  server: {
    host: "127.0.0.1",
    port: 3001,
    strictPort: true,
  },
});
