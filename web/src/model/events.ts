export type MemoryClass = "file_hot" | "file_cold" | "anon_hot" | "anon_cold";

export interface Victim {
  app_id: string;
  memory_class: MemoryClass;
  pages: number;
  whole_app_batch: boolean;
  segment_id?: string | null;
}

export interface AppSnapshot {
  app_id: string;
  resident_file_hot: number;
  resident_file_cold: number;
  resident_anon_hot: number;
  resident_anon_cold: number;
  evicted_file_hot: number;
  evicted_file_cold: number;
  evicted_anon_hot: number;
  evicted_anon_cold: number;
  launches: number;
  last_launch_step: number;
  queue_state: "active" | "inactive";
}

export interface LaunchEvent {
  step: number;
  timestamp: number;
  policy: string;
  launched_app: string;
  session_duration_seconds: number;
  accessed_pages: {
    file_hot: number;
    file_cold: number;
    anon_hot: number;
    anon_cold: number;
  };
  accessed_segments?: Partial<Record<MemoryClass, number[]>>;
  memory_before: { free_pages: number; used_pages: number };
  required_pages: {
    file_refault: number;
    anon_refault: number;
    new_anon: number;
  };
  reclaim: {
    triggered: boolean;
    target_pages: number;
    actual_pages: number;
    over_reclaim_pages: number;
    scanned_pages: number;
    victims: Victim[];
    latency: number;
    target_prediction: {
      default_target_pages: number;
      adjusted_target_pages: number;
      history_events: number;
      predicted_demand_pages: number | null;
      demand_trend: number | null;
      amplification: number | null;
      warmup: boolean;
    };
  };
  refault: {
    file_pages: number;
    anon_pages: number;
    hot_pages: number;
    cold_pages: number;
    latency: number;
    eviction_matches: {
      app_id: string;
      memory_class: MemoryClass;
      eviction_step: number;
      refault_step: number;
      pages: number;
      distance_events: number;
    }[];
    windowed_pages: Record<string, number>;
  };
  memory_after: { free_pages: number; used_pages: number };
  launch_penalty: number;
  cumulative: {
    reclaimed_pages: number;
    scanned_pages: number;
    over_reclaim_pages: number;
    refault_pages: number;
    latency: number;
  };
  apps?: AppSnapshot[];
}

function record(value: unknown, context: string): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new Error(`${context} must be an object`);
  }
  return value as Record<string, unknown>;
}

function numberValue(object: Record<string, unknown>, key: string): number {
  const value = object[key];
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new Error(`${key} must be a finite number`);
  }
  return value;
}

function stringValue(object: Record<string, unknown>, key: string): string {
  const value = object[key];
  if (typeof value !== "string" || value.length === 0) {
    throw new Error(`${key} must be a non-empty string`);
  }
  return value;
}

function nullableNumberValue(
  object: Record<string, unknown>,
  key: string,
): number | null {
  if (object[key] === null) return null;
  return numberValue(object, key);
}

export function validateLaunchEvent(value: unknown): LaunchEvent {
  const root = record(value, "event");
  const reclaim = record(root["reclaim"], "reclaim");
  const cumulative = record(root["cumulative"], "cumulative");
  const memoryAfter = record(root["memory_after"], "memory_after");
  const refault = record(root["refault"], "refault");
  numberValue(root, "step");
  stringValue(root, "policy");
  stringValue(root, "launched_app");
  numberValue(root, "launch_penalty");
  numberValue(reclaim, "target_pages");
  numberValue(reclaim, "actual_pages");
  const prediction = record(
    reclaim["target_prediction"],
    "reclaim.target_prediction",
  );
  numberValue(prediction, "default_target_pages");
  numberValue(prediction, "adjusted_target_pages");
  numberValue(prediction, "history_events");
  nullableNumberValue(prediction, "predicted_demand_pages");
  nullableNumberValue(prediction, "demand_trend");
  nullableNumberValue(prediction, "amplification");
  if (typeof prediction["warmup"] !== "boolean") {
    throw new Error("reclaim.target_prediction.warmup must be a boolean");
  }
  numberValue(cumulative, "latency");
  numberValue(memoryAfter, "free_pages");
  if (!Array.isArray(reclaim["victims"])) {
    throw new Error("reclaim.victims must be an array");
  }
  if (!Array.isArray(refault["eviction_matches"])) {
    throw new Error("refault.eviction_matches must be an array");
  }
  record(refault["windowed_pages"], "refault.windowed_pages");
  if (root["apps"] !== undefined && !Array.isArray(root["apps"])) {
    throw new Error("apps must be an array when present");
  }
  return value as LaunchEvent;
}

export function parseEventLog(text: string): LaunchEvent[] {
  return text
    .split(/\r?\n/u)
    .filter((line) => line.trim().length > 0)
    .map((line, index) => {
      try {
        return validateLaunchEvent(JSON.parse(line) as unknown);
      } catch (error) {
        const message = error instanceof Error ? error.message : String(error);
        throw new Error(`invalid event log line ${index + 1}: ${message}`, {
          cause: error,
        });
      }
    });
}
