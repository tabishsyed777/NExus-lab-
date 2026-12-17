import { describe, expect, it } from "vitest";

import { isAnalysisDoc, isResultsDoc, metricOf, parseArtifactJson } from "./results";

describe("result document helpers", () => {
  it("parses JSON artifacts defensively", () => {
    expect(parseArtifactJson('{"a": 1}')).toEqual({ a: 1 });
    expect(parseArtifactJson("not json")).toBeNull();
    expect(parseArtifactJson("")).toBeNull();
  });

  it("recognizes analysis documents", () => {
    expect(isAnalysisDoc({ pooled: { ppo: { n: 3 } } })).toBe(true);
    expect(isAnalysisDoc({ claims: [] })).toBe(true);
    expect(isAnalysisDoc({ runs: [] })).toBe(false);
    expect(isAnalysisDoc([])).toBe(false);
    expect(isAnalysisDoc(null)).toBe(false);
  });

  it("recognizes results documents", () => {
    expect(isResultsDoc({ runs: [], summary: {} })).toBe(true);
    expect(isResultsDoc({ spec_name: "x" })).toBe(true);
    expect(isResultsDoc({ pooled: {} })).toBe(false);
  });

  it("extracts numeric metrics only", () => {
    const run = {
      algorithm: "ppo",
      variant: "v1",
      seed: 1,
      status: "completed",
      metrics: { eval_success_rate: 0.5, weird: "x", missing_null: null },
    };
    expect(metricOf(run, "eval_success_rate")).toBe(0.5);
    expect(metricOf(run, "weird")).toBeNull();
    expect(metricOf(run, "missing_null")).toBeNull();
    expect(metricOf(run, "absent")).toBeNull();
  });
});
