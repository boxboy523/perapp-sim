import { describe, expect, it } from "vitest";

import { aggregateSensitivity, parseSensitivitySummary } from "./sensitivity";

const row = {
  run_id: "run-42",
  seed: 42,
  policy: "lru",
  sweep__system__capacity_pages: 250000,
  sweep__app_profile__size_dispersion_sigma: 0.5,
  sweep__app_profile__override_hot_ratio: 0.3,
  average_launch_penalty: 10,
  total_simulated_latency: 100,
  oracle_regret: 20,
  total_refault_pages: 30,
  hot_refault_pages: 5,
  total_reclaimed_pages: 40,
};

describe("sensitivity summary", () => {
  it("parses combined batch rows", () => {
    expect(parseSensitivitySummary(JSON.stringify([row]))[0]?.policy).toBe(
      "lru",
    );
  });

  it("filters fixed factors and averages repetitions", () => {
    const rows = parseSensitivitySummary(
      JSON.stringify([
        row,
        { ...row, run_id: "run-43", seed: 43, average_launch_penalty: 14 },
        {
          ...row,
          run_id: "other",
          sweep__app_profile__override_hot_ratio: 0.5,
        },
      ]),
    );
    const points = aggregateSensitivity(
      rows,
      "sweep__system__capacity_pages",
      {
        sweep__app_profile__size_dispersion_sigma: 0.5,
        sweep__app_profile__override_hot_ratio: 0.3,
      },
      "average_launch_penalty",
    );
    expect(points).toEqual([
      { policy: "lru", factorValue: 250000, mean: 12, samples: 2 },
    ]);
  });

  it("rejects a per-run summary without sweep fields", () => {
    expect(() =>
      parseSensitivitySummary(JSON.stringify([{ policy: "lru" }])),
    ).toThrow();
  });
});
