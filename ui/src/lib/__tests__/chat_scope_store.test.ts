// Pure-logic specs for the chat scope zustand store + the selector
// helpers. Hits the underlying store directly via `.getState()` so the
// spec runs without React.

import { beforeEach, describe, expect, it } from "vitest";

import {
  selectDevices,
  selectServices,
  selectSituations,
  useChatScope,
} from "../chat_scope_store";

beforeEach(() => {
  useChatScope.getState().clear();
});

describe("chat_scope_store", () => {
  it("adds and removes scope items by composite key", () => {
    const s = useChatScope.getState();
    s.add({ kind: "device", id: "par-edge-01" });
    s.add({ kind: "device", id: "par-edge-01" }); // dedupe
    s.add({ kind: "service", id: "svc-1" });
    expect(useChatScope.getState().items).toHaveLength(2);
    s.remove("device", "par-edge-01");
    expect(useChatScope.getState().items).toHaveLength(1);
    expect(useChatScope.getState().has("service", "svc-1")).toBe(true);
  });

  it("clear empties all scope", () => {
    const s = useChatScope.getState();
    s.add({ kind: "device", id: "a" });
    s.add({ kind: "device", id: "b" });
    s.clear();
    expect(useChatScope.getState().items).toHaveLength(0);
  });

  it("replace overwrites scope wholesale", () => {
    const s = useChatScope.getState();
    s.add({ kind: "device", id: "a" });
    s.replace([
      { kind: "situation", id: "sit-1" },
      { kind: "service", id: "svc-2" },
    ]);
    expect(useChatScope.getState().items.map((i) => i.kind).sort()).toEqual([
      "service",
      "situation",
    ]);
  });

  it("selectors split items by kind", () => {
    const s = useChatScope.getState();
    s.add({ kind: "device", id: "a" });
    s.add({ kind: "service", id: "svc-1" });
    s.add({ kind: "situation", id: "sit-1" });
    const state = useChatScope.getState();
    expect(selectDevices(state)).toEqual(["a"]);
    expect(selectServices(state)).toEqual(["svc-1"]);
    expect(selectSituations(state)).toEqual(["sit-1"]);
  });
});
