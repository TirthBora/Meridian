import { describe, expect, it } from "vitest";
import {
  formatCostUsd,
  formatDurationMs,
  formatRelativeTime,
  formatTimestamp,
  formatTokens,
  truncateId,
} from "@/lib/formatters";

describe("formatTokens", () => {
  it("formats zero and nil values cleanly", () => {
    expect(formatTokens(0)).toBe("0");
    expect(formatTokens(null)).toBe("0");
    expect(formatTokens(undefined)).toBe("0");
    expect(formatTokens(NaN)).toBe("0");
  });

  it("formats counts under 1,000 as locale numbers", () => {
    expect(formatTokens(450)).toBe("450");
  });

  it("formats counts in thousands with 'k' suffix", () => {
    expect(formatTokens(1200)).toBe("1.2k");
    expect(formatTokens(95000)).toBe("95.0k");
  });

  it("formats counts in millions with 'M' suffix", () => {
    expect(formatTokens(1_500_000)).toBe("1.50M");
    expect(formatTokens(24_800_000)).toBe("24.80M");
  });
});

describe("formatCostUsd", () => {
  it("formats nil and zero costs", () => {
    expect(formatCostUsd(null)).toBe("$0.000");
    expect(formatCostUsd(undefined)).toBe("$0.000");
    expect(formatCostUsd(0)).toBe("$0.000");
  });

  it("formats sub-cent micro-costs with 5 decimals", () => {
    expect(formatCostUsd(0.00015)).toBe("$0.00015");
  });

  it("formats normal costs with 3 decimals", () => {
    expect(formatCostUsd(0.125)).toBe("$0.125");
    expect(formatCostUsd(14.5)).toBe("$14.500");
  });
});

describe("formatDurationMs", () => {
  it("returns dash for nil or negative values", () => {
    expect(formatDurationMs(null)).toBe("—");
    expect(formatDurationMs(undefined)).toBe("—");
    expect(formatDurationMs(-10)).toBe("—");
  });

  it("formats sub-second latencies in milliseconds", () => {
    expect(formatDurationMs(342)).toBe("342ms");
  });

  it("formats seconds with 1 decimal", () => {
    expect(formatDurationMs(4500)).toBe("4.5s");
  });

  it("formats durations over one minute", () => {
    expect(formatDurationMs(125000)).toBe("2m 5s");
  });
});

describe("formatTimestamp", () => {
  it("handles empty or invalid inputs", () => {
    expect(formatTimestamp(null)).toBe("—");
    expect(formatTimestamp("invalid-date")).toBe("—");
  });

  it("formats valid ISO timestamp into UTC string", () => {
    const formatted = formatTimestamp("2026-11-28T16:30:00.000Z");
    expect(formatted).toBe("2026-11-28 16:30:00 UTC");
  });
});

describe("formatRelativeTime", () => {
  it("handles nil and invalid dates", () => {
    expect(formatRelativeTime(null)).toBe("—");
    expect(formatRelativeTime("invalid")).toBe("—");
  });

  it("formats recent timestamps", () => {
    const justNow = new Date(Date.now() - 2000).toISOString();
    expect(formatRelativeTime(justNow)).toBe("just now");
  });
});

describe("truncateId", () => {
  it("truncates long strings to specified length", () => {
    expect(truncateId("1234567890abcdef", 8)).toBe("12345678");
  });

  it("preserves strings shorter than length", () => {
    expect(truncateId("short", 8)).toBe("short");
  });

  it("handles nil inputs", () => {
    expect(truncateId(null)).toBe("—");
  });
});
