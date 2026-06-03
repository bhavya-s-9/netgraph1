// Iter 13 E2E — Playwright spec scaffold.
//
// Per the Iter 13 deliverables list (test row): open Map → box-select 3
// devices → click "Run impact analysis" tile → assert response renders
// with at least one `## Final Verdict` section + a customer-impact table.
//
// NOT WIRED YET. This file documents the assertions and intent. The
// Playwright runtime is NOT in package.json — adding it requires sign-off
// per the brief ("ask before adding any new npm dependency"). To enable:
//   1. npm i -D @playwright/test
//   2. npx playwright install --with-deps chromium
//   3. add `"e2e": "playwright test"` to package.json scripts
//   4. run with VITE_AGENTS_MOCK=1 (default) so fixtures back the chat
//
// Once enabled, uncomment the imports and remove the noop test.

// import { test, expect } from "@playwright/test";

// test.describe("Iter 13 chat pane", () => {
//   test("Map → scope → tile → response renders Final Verdict + customer table", async ({ page }) => {
//     await page.goto("http://127.0.0.1:3030/map");
//
//     // Box-select 3 devices in the topology canvas. Selector depends on
//     // the Cytoscape wrapper exposing a test hook — TopologyCanvas needs
//     // a `data-testid="topology-canvas"` hook added before this spec
//     // runs.
//     const canvas = page.getByTestId("topology-canvas");
//     const box = await canvas.boundingBox();
//     if (!box) throw new Error("topology canvas not visible");
//     await page.mouse.move(box.x + 20, box.y + 20);
//     await page.mouse.down();
//     await page.mouse.move(box.x + 300, box.y + 200);
//     await page.mouse.up();
//
//     // Pane is always-open by default; click the customer-impact prompt
//     // tile (visible on /map empty-state).
//     await page.getByRole("button", { name: /impact on scope/i }).click();
//
//     // Final Verdict block is data-testid="final-verdict".
//     await expect(page.getByTestId("final-verdict")).toBeVisible();
//
//     // Switch the chat prompt to ask for customer impact so the
//     // customer_impact intent fires.
//     await page.getByLabel("Chat prompt").fill("show customer impact for scope");
//     await page.getByRole("button", { name: "Send" }).click();
//     await expect(page.getByTestId("customer-impact")).toBeVisible();
//     await expect(page.getByRole("table")).toContainText(/Severity/i);
//   });
// });

// Noop placeholder so the file imports cleanly under any test runner.
export {};
