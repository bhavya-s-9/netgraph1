import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "node:path";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    host: "127.0.0.1",
    // ADR-0016: Operator Console on 3030 (Sim Console scaffolded on 3001 later).
    port: 3030,
    strictPort: true,
  },
});
