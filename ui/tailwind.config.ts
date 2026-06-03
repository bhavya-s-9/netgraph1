import type { Config } from "tailwindcss";

// Operator console design system.
//
// Aesthetic direction (2026-06-02): modern + functional — Vercel / Linear
// grade dashboard. Deep neutral surfaces, single signal-cyan accent, soft
// layered shadows, generous spacing, Geist Sans + Geist Mono. Severity
// colors stay semantic (red / amber / blue) so an on-call operator can
// scan an alarm board in <100ms.

const config: Config = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        bg: {
          primary: "#0a0a0c",      // app shell
          secondary: "#111114",    // panel surface
          tertiary: "#17171b",     // card / raised surface
          elevated: "#1f1f25",     // hover / active row
        },
        border: {
          DEFAULT: "#1f1f25",      // default hairline (also used by legacy `border`)
          hair: "#1f1f25",
          strong: "#2a2a32",       // emphasised dividers + form fields
        },
        text: {
          primary: "#f5f5f7",      // foreground
          secondary: "#c4c4cc",    // strong labels
          muted: "#8a8a96",        // metadata / captions
          dim: "#56565f",          // disabled
        },
        accent: {
          DEFAULT: "#06b6d4",      // cyan-500 — the single signal accent
          deep: "#0891b2",         // cyan-600 — pressed / active
          glow: "#22d3ee",         // cyan-400 — focus glow
          soft: "#cffafe",         // cyan-100 — text-on-accent if needed
        },
        severity: {
          critical: "#ef4444",     // red-500
          high: "#f59e0b",         // amber-500
          medium: "#eab308",       // yellow-500
          low: "#06b6d4",          // cyan-500
        },
        status: {
          awaiting: "#f59e0b",
          ok: "#10b981",           // emerald-500
          closedOk: "#10b981",
          escalated: "#ef4444",
          inflight: "#06b6d4",
        },
        confidence: {
          high: "#10b981",
          medium: "#f59e0b",
          low: "#ef4444",
        },
      },
      fontFamily: {
        sans: [
          "'Geist'",
          "'Geist Sans Fallback'",
          "system-ui",
          "-apple-system",
          "BlinkMacSystemFont",
          "Segoe UI",
          "sans-serif",
        ],
        mono: [
          "'Geist Mono'",
          "'Geist Mono Fallback'",
          "ui-monospace",
          "SFMono-Regular",
          "Menlo",
          "monospace",
        ],
        display: [
          "'Geist'",
          "'Geist Sans Fallback'",
          "system-ui",
          "sans-serif",
        ],
      },
      fontSize: {
        "2xs": ["0.6875rem", { lineHeight: "1rem", letterSpacing: "0.01em" }],
      },
      letterSpacing: {
        chrome: "0.04em",          // for small-cap label text
      },
      borderRadius: {
        // Slightly more generous than Tailwind defaults — modern dashboards
        // sit closer to 10px than 6px on card chrome.
        card: "10px",
        pill: "9999px",
      },
      boxShadow: {
        // Soft layered shadows for cards + popovers; nothing harsh.
        card:
          "0 1px 0 0 rgba(255, 255, 255, 0.03) inset, 0 1px 2px 0 rgba(0, 0, 0, 0.5)",
        popover:
          "0 1px 0 0 rgba(255, 255, 255, 0.04) inset, 0 8px 24px -8px rgba(0, 0, 0, 0.6), 0 2px 6px -2px rgba(0, 0, 0, 0.4)",
        focus:
          "0 0 0 1px var(--accent), 0 0 0 4px rgba(6, 182, 212, 0.18)",
      },
      backgroundImage: {
        // Very faint atmosphere — never enough to read as a gradient,
        // just enough to lift the shell off pure black.
        "app-atmosphere":
          "radial-gradient(ellipse 1100px 600px at 25% -5%, rgba(6, 182, 212, 0.04), transparent 60%)",
        // Hairline grid for chart / map backgrounds only — not in chrome.
        "grid-faint":
          "linear-gradient(to right, rgba(255, 255, 255, 0.02) 1px, transparent 1px), linear-gradient(to bottom, rgba(255, 255, 255, 0.02) 1px, transparent 1px)",
      },
      backgroundSize: {
        "grid-faint": "32px 32px",
      },
      animation: {
        "pulse-soft":
          "pulse-soft 2.4s cubic-bezier(0.4, 0, 0.6, 1) infinite",
        shimmer: "shimmer 1.6s linear infinite",
      },
      keyframes: {
        "pulse-soft": {
          "0%, 100%": { opacity: "1" },
          "50%": { opacity: "0.55" },
        },
        shimmer: {
          "0%": { backgroundPosition: "-200% 0" },
          "100%": { backgroundPosition: "200% 0" },
        },
      },
    },
  },
  plugins: [],
};

export default config;
