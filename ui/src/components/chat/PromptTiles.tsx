// Empty-state suggestion tiles. Per netoai_parity_gaps.md E4. Tab-specific
// prompts surface here once Iter 12 NL router ships; for now, render
// placeholder tiles keyed by current route. Caller injects route via prop
// so this component avoids react-router import cycles.

export interface PromptTile {
  title: string;
  prompt: string;
}

const DEFAULT_TILES: PromptTile[] = [
  {
    title: "Top 5 paths",
    prompt: "Get top 5 paths between edge-par-01 and edge-fra-01.",
  },
  {
    title: "Sellable bandwidth",
    prompt: "How much bandwidth can we sell between Paris and Frankfurt?",
  },
  {
    title: "Run impact analysis",
    prompt: "Run a full impact analysis on the scoped devices.",
  },
  {
    title: "Upgrade roadmap",
    prompt: "Show me the worst link in this region.",
  },
];

const PER_ROUTE: Record<string, PromptTile[]> = {
  "/map": [
    { title: "Impact on scope", prompt: "Show customer impact for selected devices." },
    { title: "Alternate paths", prompt: "List alternate paths if these links fail." },
    { title: "Top sellable", prompt: "Top 5 sellable-bandwidth pairs in this region." },
    { title: "Worst link", prompt: "Which scoped link has the worst reliability?" },
  ],
  "/operations": [
    { title: "Why promoted?", prompt: "Why did the scoped situation promote?" },
    { title: "Recent similar", prompt: "Show similar situations from the last 7 days." },
    { title: "Customer impact", prompt: "Which customers are affected right now?" },
    { title: "Recommended action", prompt: "What does the agent recommend for this situation?" },
  ],
  "/diagnostics": [
    { title: "Evidence chain", prompt: "Walk me through the evidence chain for this situation." },
    { title: "Confidence", prompt: "Why is confidence MEDIUM and not HIGH?" },
    { title: "Plan diff", prompt: "Show the rendered config diff for the proposed plan." },
    { title: "Rollback path", prompt: "What is the rollback procedure if this fails?" },
  ],
  "/what-if": [
    { title: "Degrade link", prompt: "What happens if link X drops to 50% capacity?" },
    { title: "Add service", prompt: "Can we provision 10 Gbps gold service A → B?" },
    { title: "Customer view", prompt: "Which customers break SLA in this scenario?" },
    { title: "Compare paths", prompt: "Compare ISIS vs FlexAlgo for this service." },
  ],
  "/customer-ops": [
    { title: "SLA breaches", prompt: "Which customers in scope are near SLA breach?" },
    { title: "Renegotiation", prompt: "Suggest SLA renegotiation for gold customers." },
    { title: "Notifications", prompt: "Draft customer notification for current outage." },
    { title: "Customer impact", prompt: "Run customer impact analysis on scope." },
  ],
  "/upgrade-roadmap": [
    { title: "Plan upgrade", prompt: "Plan the upgrade for the focused link." },
    { title: "Sellable bandwidth", prompt: "How much bandwidth can we sell on this link?" },
    { title: "Justify cost", prompt: "Justify upgrade cost using forecast + customer impact." },
    { title: "Sequence work", prompt: "Sequence the maintenance windows for top 3 roadmap items." },
  ],
};

interface PromptTilesProps {
  route: string;
  onPick: (prompt: string) => void;
}

export default function PromptTiles({ route, onPick }: PromptTilesProps) {
  const tiles = PER_ROUTE[route] ?? DEFAULT_TILES;
  return (
    <div className="grid grid-cols-2 gap-2 p-3">
      {tiles.map((t) => (
        <button
          key={t.title}
          type="button"
          onClick={() => onPick(t.prompt)}
          className="text-left rounded-md border border-bg-tertiary bg-bg-secondary p-2 hover:border-[var(--accent)] hover:bg-bg-tertiary"
        >
          <div className="text-xs font-semibold text-text-primary">{t.title}</div>
          <div className="text-xs text-text-muted mt-1 line-clamp-2">{t.prompt}</div>
        </button>
      ))}
    </div>
  );
}
