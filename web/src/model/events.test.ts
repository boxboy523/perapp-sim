import { describe, expect, it } from "vitest";

import { parseEventLog } from "./events";

const event = {
  step: 0,
  timestamp: 0,
  policy: "lru",
  launched_app: "app-a",
  session_duration_seconds: 1,
  accessed_pages: { file_hot: 1, file_cold: 0, anon_hot: 0, anon_cold: 0 },
  accessed_segments: { file_hot: [0] },
  memory_before: { free_pages: 10, used_pages: 0 },
  required_pages: { file_refault: 1, anon_refault: 0, new_anon: 0 },
  reclaim: {
    triggered: false,
    target_pages: 0,
    actual_pages: 0,
    over_reclaim_pages: 0,
    scanned_pages: 0,
    victims: [],
    latency: 0,
    target_prediction: {
      default_target_pages: 0,
      adjusted_target_pages: 0,
      history_events: 0,
      predicted_demand_pages: null,
      demand_trend: null,
      amplification: null,
      warmup: false,
    },
  },
  refault: {
    file_pages: 1,
    anon_pages: 0,
    hot_pages: 1,
    cold_pages: 0,
    latency: 3,
    eviction_matches: [],
    windowed_pages: { "1": 0, "5": 0 },
  },
  memory_after: { free_pages: 9, used_pages: 1 },
  launch_penalty: 3,
  cumulative: {
    reclaimed_pages: 0,
    scanned_pages: 0,
    over_reclaim_pages: 0,
    refault_pages: 1,
    latency: 3,
  },
};

describe("parseEventLog", () => {
  it("parses non-empty JSONL lines", () => {
    expect(parseEventLog(`${JSON.stringify(event)}\n`)).toEqual([event]);
  });

  it("reports the invalid line number", () => {
    expect(() => parseEventLog(`${JSON.stringify(event)}\n{}`)).toThrow(
      "line 2",
    );
  });
});
