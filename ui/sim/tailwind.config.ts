import type { Config } from "tailwindcss";

// Design tokens per docs_netgraph/08-design_plan.md "Visual differentiation from
// Operator Console". Same dark theme, but amber accent (--accent-sim: #cc6600)
// so screen recordings cannot be confused with the operator side.
const config: Config = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        bg: {
          primary: "#0f1419",
          secondary: "#1a1f2e",
          tertiary: "#252b3a",
        },
        text: {
          primary: "#e8eef5",
          muted: "#8a93a3",
        },
        // Sim Console uses amber instead of telecom blue.
        accent: "#cc6600",
        severity: {
          critical: "#d4263e",
          high: "#f56600",
          medium: "#f5b400",
          low: "#4287f5",
        },
        fault: {
          // Fault state ringing colour for the topology graph.
          active: "#cc6600",
          cleared: "#2ea043",
        },
      },
      fontFamily: {
        sans: ["-apple-system", "BlinkMacSystemFont", "Segoe UI", "sans-serif"],
        mono: ["JetBrains Mono", "Cascadia Code", "monospace"],
      },
    },
  },
  plugins: [],
};

export default config;
