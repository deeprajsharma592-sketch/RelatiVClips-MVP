import { expect, it } from "vitest";
import sitemap from "../app/sitemap";
import {
  BENCHMARK_CHECKS,
  BENCHMARK_METRICS,
  BENCHMARK_SOURCES,
  BENCHMARK_STATUS,
  BENCHMARK_TOOLS,
} from "./benchmark";

it("describes a complete pilot protocol without publishing results", () => {
  expect(BENCHMARK_TOOLS).toHaveLength(5);
  expect(BENCHMARK_METRICS.length).toBeGreaterThanOrEqual(6);
  expect(BENCHMARK_CHECKS).toHaveLength(4);
  expect(
    BENCHMARK_SOURCES.solo + BENCHMARK_SOURCES.twoPerson + BENCHMARK_SOURCES.panel,
  ).toBe(BENCHMARK_SOURCES.total);
});

it("only lists the benchmark when results are publishable", () => {
  const listed = sitemap().some((entry) => entry.url.endsWith("/benchmark"));
  expect(listed).toBe(BENCHMARK_STATUS === "published");
});
