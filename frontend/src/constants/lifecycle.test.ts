import { describe, expect, it } from "vitest";

import {
  STAGES,
  isTerminalStatus,
  nodeColor,
  sessionStatusTone,
  stageIndex,
} from "./lifecycle";

describe("lifecycle metadata", () => {
  it("covers the full 17-stage lifecycle in order", () => {
    expect(STAGES).toHaveLength(17);
    expect(STAGES[0].state).toBe("OBJECTIVE_RECEIVED");
    expect(STAGES[1].state).toBe("SAFETY_REVIEW");
    expect(STAGES[16].state).toBe("COMPLETED");
    expect(stageIndex("EXPERIMENT_APPROVAL")).toBe(6);
    expect(stageIndex("UNKNOWN")).toBe(-1);
  });

  it("maps statuses to tones", () => {
    expect(sessionStatusTone("completed")).toBe("green");
    expect(sessionStatusTone("running")).toBe("violet");
    expect(sessionStatusTone("awaiting_approval")).toBe("amber");
    expect(sessionStatusTone("failed")).toBe("red");
    expect(sessionStatusTone("whatever")).toBe("gray");
  });

  it("knows terminal statuses", () => {
    for (const status of ["completed", "cancelled", "failed", "budget_exceeded"]) {
      expect(isTerminalStatus(status)).toBe(true);
    }
    expect(isTerminalStatus("paused")).toBe(false);
    expect(isTerminalStatus("running")).toBe(false);
  });

  it("assigns a color to every node type", () => {
    expect(nodeColor("finding")).toBe("#34d399");
    expect(nodeColor("unknown-type")).toBe("#8b93a4");
  });
});
