import { describe, expect, it } from "vitest";

import { parseMultiUserSummary, rankedPolicies } from "./multi_user";

const policy = {
  win_or_tie_users: 1,
  win_or_tie_ratio: 0.5,
  launch_weighted_win_or_tie_ratio: 0.75,
  mean_penalty_per_launch: 20,
  mean_oracle_regret_per_launch: 5,
  launch_weighted_penalty: 15,
  launch_weighted_oracle_regret: 3,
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
});
