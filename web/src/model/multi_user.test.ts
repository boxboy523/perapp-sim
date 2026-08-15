import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";

import { parseMultiUserSummary, rankedPolicies } from "./multi_user";

const policy = {
  win_or_tie_users: 1,
  win_or_tie_ratio: 0.5,
  launch_weighted_win_or_tie_ratio: 0.75,
  mean_penalty_per_launch: 20,
  mean_oracle_regret_per_launch: 5,
  launch_weighted_penalty: 15,
  launch_weighted_oracle_regret: 3,
  windowed_refault_pages: { "5": 10 },
  windowed_refault_eligible_pages: { "5": 20 },
  windowed_refault_rates: { "5": 0.5 },
};

describe("multi-user summary", () => {
  it("parses and ranks by launch-weighted penalty", () => {
    const summary = parseMultiUserSummary(
      JSON.stringify({
        users: 2,
        workers: 2,
        max_events_per_user: 500,
        total_launches: 750,
        tie_users: 0,
        winner_sets: { fast: 2 },
        policies: {
          slow: { ...policy, launch_weighted_penalty: 30 },
          fast: policy,
        },
      }),
    );
    expect(summary.total_launches).toBe(750);
    expect(rankedPolicies(summary)[0]?.[0]).toBe("fast");
  });

  it("rejects summaries without weighted fields", () => {
    expect(() => parseMultiUserSummary('{"policies":{}}')).toThrow();
  });

  it("parses the bundled LSApp summary", () => {
    const summary = parseMultiUserSummary(
      readFileSync(
        new URL(
          "../../public/examples/multi-user/winner-summary.json",
          import.meta.url,
        ),
        "utf8",
      ),
    );

    expect(summary.users).toBe(291);
    expect(
      summary.policies["perapp-old-first"]?.windowed_refault_rates["20"],
    ).toBeGreaterThan(0);
  });
});
