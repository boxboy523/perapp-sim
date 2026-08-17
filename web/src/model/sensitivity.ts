export const sensitivityFactors = [
  "sweep__system__capacity_pages",
  "sweep__app_profile__size_dispersion_sigma",
  "sweep__app_profile__override_hot_ratio",
] as const;

export type SensitivityFactor = (typeof sensitivityFactors)[number];

export const sensitivityMetrics = [
  "average_launch_penalty",
  "total_simulated_latency",
  "oracle_regret",
  "total_refault_pages",
  "hot_refault_pages",
  "total_reclaimed_pages",
] as const;

export type SensitivityMetric = (typeof sensitivityMetrics)[number];

export interface SensitivityRow {
  run_id: string;
  seed: number;
  policy: string;
  sweep__system__capacity_pages: number;
  sweep__app_profile__size_dispersion_sigma: number;
  sweep__app_profile__override_hot_ratio: number;
  average_launch_penalty: number;
  total_simulated_latency: number;
  oracle_regret: number | null;
  total_refault_pages: number;
  hot_refault_pages: number;
  total_reclaimed_pages: number;
}

export interface SensitivityPoint {
  policy: string;
  factorValue: number;
  mean: number;
  samples: number;
}

function objectField(value: unknown, name: string): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new Error(`invalid sensitivity summary: ${name} must be an object`);
  }
  return value as Record<string, unknown>;
}

function numberField(value: unknown, name: string): number {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new Error(`invalid sensitivity summary: ${name} must be a number`);
  }
  return value;
}

export function parseSensitivitySummary(text: string): SensitivityRow[] {
  const value = JSON.parse(text) as unknown;
  if (!Array.isArray(value) || value.length === 0) {
    throw new Error(
      "invalid sensitivity summary: root must be a non-empty array",
    );
  }
  return value.map((item, index) => {
    const row = objectField(item, `row ${index}`);
    const stringField = (name: string): string => {
      const field = row[name];
      if (typeof field !== "string" || field.length === 0) {
        throw new Error(`invalid sensitivity summary: row ${index}.${name}`);
      }
      return field;
    };
    const numeric = (name: string): number =>
      numberField(row[name], `row ${index}.${name}`);
    const regret = row["oracle_regret"];
    return {
      run_id: stringField("run_id"),
      seed: numeric("seed"),
      policy: stringField("policy"),
      sweep__system__capacity_pages: numeric("sweep__system__capacity_pages"),
      sweep__app_profile__size_dispersion_sigma: numeric(
        "sweep__app_profile__size_dispersion_sigma",
      ),
      sweep__app_profile__override_hot_ratio: numeric(
        "sweep__app_profile__override_hot_ratio",
      ),
      average_launch_penalty: numeric("average_launch_penalty"),
      total_simulated_latency: numeric("total_simulated_latency"),
      oracle_regret:
        regret === null
          ? null
          : numberField(regret, `row ${index}.oracle_regret`),
      total_refault_pages: numeric("total_refault_pages"),
      hot_refault_pages: numeric("hot_refault_pages"),
      total_reclaimed_pages: numeric("total_reclaimed_pages"),
    };
  });
}

export function uniqueFactorValues(
  rows: SensitivityRow[],
  factor: SensitivityFactor,
): number[] {
  return [...new Set(rows.map((row) => row[factor]))].sort((a, b) => a - b);
}

export function aggregateSensitivity(
  rows: SensitivityRow[],
  xFactor: SensitivityFactor,
  fixed: Partial<Record<SensitivityFactor, number>>,
  metric: SensitivityMetric,
): SensitivityPoint[] {
  const groups = new Map<
    string,
    { policy: string; x: number; values: number[] }
  >();
  for (const row of rows) {
    if (
      sensitivityFactors.some(
        (factor) =>
          factor !== xFactor &&
          fixed[factor] !== undefined &&
          row[factor] !== fixed[factor],
      )
    )
      continue;
    const value = row[metric];
    if (value === null) continue;
    const key = `${row.policy}\u0000${row[xFactor]}`;
    const group = groups.get(key) ?? {
      policy: row.policy,
      x: row[xFactor],
      values: [],
    };
    group.values.push(value);
    groups.set(key, group);
  }
  return [...groups.values()]
    .map((group) => ({
      policy: group.policy,
      factorValue: group.x,
      mean:
        group.values.reduce((sum, value) => sum + value, 0) /
        group.values.length,
      samples: group.values.length,
    }))
    .sort(
      (a, b) =>
        a.factorValue - b.factorValue || a.policy.localeCompare(b.policy),
    );
}
