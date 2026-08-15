export interface PolicyAggregate {
  win_or_tie_users: number;
  win_or_tie_ratio: number;
  launch_weighted_win_or_tie_ratio: number;
  mean_penalty_per_launch: number;
  mean_oracle_regret_per_launch: number;
  launch_weighted_penalty: number;
  launch_weighted_oracle_regret: number;
  windowed_refault_pages: Record<string, number>;
  windowed_refault_eligible_pages: Record<string, number>;
  windowed_refault_rates: Record<string, number | null>;
}

export interface MultiUserSummary {
  users: number;
  workers: number;
  max_events_per_user: number;
  total_launches: number;
  tie_users: number;
  winner_sets: Record<string, number>;
  policies: Record<string, PolicyAggregate>;
}

function numberField(value: unknown, name: string): number {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new Error(`invalid multi-user summary: ${name} must be a number`);
  }
  return value;
}

function objectField(value: unknown, name: string): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new Error(`invalid multi-user summary: ${name} must be an object`);
  }
  return value as Record<string, unknown>;
}

function numberRecord(
  value: unknown,
  name: string,
  nullable = false,
): Record<string, number | null> {
  const object = objectField(value, name);
  return Object.fromEntries(
    Object.entries(object).map(([key, item]) => {
      if (nullable && item === null) return [key, null];
      return [key, numberField(item, `${name}.${key}`)];
    }),
  );
}

export function parseMultiUserSummary(text: string): MultiUserSummary {
  const root = objectField(JSON.parse(text) as unknown, "root");
  const rawPolicies = objectField(root["policies"], "policies");
  const policies: Record<string, PolicyAggregate> = {};
  for (const [name, rawPolicy] of Object.entries(rawPolicies)) {
    const policy = objectField(rawPolicy, `policies.${name}`);
    policies[name] = {
      win_or_tie_users: numberField(
        policy["win_or_tie_users"],
        `${name}.win_or_tie_users`,
      ),
      win_or_tie_ratio: numberField(
        policy["win_or_tie_ratio"],
        `${name}.win_or_tie_ratio`,
      ),
      launch_weighted_win_or_tie_ratio: numberField(
        policy["launch_weighted_win_or_tie_ratio"],
        `${name}.launch_weighted_win_or_tie_ratio`,
      ),
      mean_penalty_per_launch: numberField(
        policy["mean_penalty_per_launch"],
        `${name}.mean_penalty_per_launch`,
      ),
      mean_oracle_regret_per_launch: numberField(
        policy["mean_oracle_regret_per_launch"],
        `${name}.mean_oracle_regret_per_launch`,
      ),
      launch_weighted_penalty: numberField(
        policy["launch_weighted_penalty"],
        `${name}.launch_weighted_penalty`,
      ),
      launch_weighted_oracle_regret: numberField(
        policy["launch_weighted_oracle_regret"],
        `${name}.launch_weighted_oracle_regret`,
      ),
      windowed_refault_pages: numberRecord(
        policy["windowed_refault_pages"],
        `${name}.windowed_refault_pages`,
      ) as Record<string, number>,
      windowed_refault_eligible_pages: numberRecord(
        policy["windowed_refault_eligible_pages"],
        `${name}.windowed_refault_eligible_pages`,
      ) as Record<string, number>,
      windowed_refault_rates: numberRecord(
        policy["windowed_refault_rates"],
        `${name}.windowed_refault_rates`,
        true,
      ),
    };
  }
  if (Object.keys(policies).length === 0) {
    throw new Error("invalid multi-user summary: policies must not be empty");
  }
  const rawWinnerSets = objectField(root["winner_sets"], "winner_sets");
  const winnerSets = Object.fromEntries(
    Object.entries(rawWinnerSets).map(([name, value]) => [
      name,
      numberField(value, `winner_sets.${name}`),
    ]),
  );
  return {
    users: numberField(root["users"], "users"),
    workers: numberField(root["workers"], "workers"),
    max_events_per_user: numberField(
      root["max_events_per_user"],
      "max_events_per_user",
    ),
    total_launches: numberField(root["total_launches"], "total_launches"),
    tie_users: numberField(root["tie_users"], "tie_users"),
    winner_sets: winnerSets,
    policies,
  };
}

export function rankedPolicies(
  summary: MultiUserSummary,
): [string, PolicyAggregate][] {
  return Object.entries(summary.policies).sort(
    ([nameA, a], [nameB, b]) =>
      a.launch_weighted_penalty - b.launch_weighted_penalty ||
      nameA.localeCompare(nameB),
  );
}
