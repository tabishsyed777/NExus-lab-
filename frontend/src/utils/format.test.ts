import { describe, expect, it } from "vitest";

import {
  formatBytes,
  formatDuration,
  percent,
  relativeTime,
  shortId,
  titleCase,
} from "./format";

describe("format helpers", () => {
  it("title-cases snake and kebab identifiers", () => {
    expect(titleCase("SANDBOX_EXECUTION")).toBe("Sandbox Execution");
    expect(titleCase("awaiting-approval")).toBe("Awaiting Approval");
  });

  it("shortens ids", () => {
    expect(shortId("abcdef123456", 6)).toBe("abcdef");
    expect(shortId("abc", 6)).toBe("abc");
    expect(shortId(null)).toBe("");
  });

  it("computes relative times against a fixed clock", () => {
    const now = Date.parse("2026-01-01T12:00:00Z");
    expect(relativeTime("2026-01-01T11:59:58Z", now)).toBe("just now");
    expect(relativeTime("2026-01-01T11:59:30Z", now)).toBe("30s ago");
    expect(relativeTime("2026-01-01T11:30:00Z", now)).toBe("30m ago");
    expect(relativeTime("2026-01-01T09:00:00Z", now)).toBe("3h ago");
    expect(relativeTime("2025-12-30T12:00:00Z", now)).toBe("2d ago");
    expect(relativeTime(null)).toBe("n/a");
  });

  it("formats durations", () => {
    expect(formatDuration(0.5)).toBe("500ms");
    expect(formatDuration(3.25)).toBe("3.3s");
    expect(formatDuration(61)).toBe("1m 1s");
    expect(formatDuration(null)).toBe("n/a");
  });

  it("formats bytes and percentages", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(2048)).toBe("2.0 KB");
    expect(formatBytes(3 * 1024 * 1024)).toBe("3.0 MB");
    expect(percent(0.456, 1)).toBe("45.6%");
    expect(percent(null)).toBe("n/a");
  });
});
