"""Summary-only LSApp experiments across independent user workloads."""

import csv
import json
import math
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean

from simulator.config import ExperimentConfig, config_hash, load_config
from simulator.metrics import PolicyMetrics
from simulator.runner import simulate_resolved_metrics
from simulator.workload import TraceStatistics

ProgressCallback = Callable[[int, int, str], None]
UserResult = tuple[str, ExperimentConfig, dict[str, PolicyMetrics], TraceStatistics]


def _user_ids(input_path: Path) -> tuple[str, ...]:
    if not input_path.is_dir():
        raise ValueError("multi-user run requires a processed LSApp directory")
    user_ids = [path.stem for path in input_path.glob("*.csv")]
    if not user_ids:
        raise ValueError(f"no processed user CSV files found in {input_path}")
    return tuple(
        sorted(user_ids, key=lambda user_id: (int(user_id), user_id))
        if all(user_id.isdigit() for user_id in user_ids)
        else sorted(user_ids)
    )


def _user_config(
    base: ExperimentConfig, user_id: str, max_events: int
) -> ExperimentConfig:
    workload = base.workload.model_copy(
        update={"user_id": user_id, "max_events": max_events}
    )
    experiment = base.experiment.model_copy(update={"name": f"lsapp-user-{user_id}"})
    return base.model_copy(update={"workload": workload, "experiment": experiment})


def _online_metrics(
    metrics: dict[str, PolicyMetrics],
) -> dict[str, PolicyMetrics]:
    return {
        policy: item
        for policy, item in metrics.items()
        if not policy.startswith("oracle-")
    }


def _simulate_user(payload: tuple[ExperimentConfig, str, int]) -> UserResult:
    """Run one user in a process-pool-safe top-level function."""
    base, user_id, max_events = payload
    config = _user_config(base, user_id, max_events)
    metrics, statistics = simulate_resolved_metrics(config)
    return user_id, config, metrics, statistics


def run_all_users(
    config_path: str | Path,
    *,
    max_events: int,
    limit: int | None = None,
    workers: int = 1,
    progress: ProgressCallback | None = None,
) -> Path:
    """Run each processed LSApp user independently and write winner statistics."""
    if max_events <= 0:
        raise ValueError("max_events must be positive")
    if limit is not None and limit <= 0:
        raise ValueError("limit must be positive")
    if workers <= 0:
        raise ValueError("workers must be positive")
    source_path = Path(config_path)
    base = load_config(source_path)
    if base.workload.source != "lsapp":
        raise ValueError("multi-user run requires workload.source = 'lsapp'")
    user_ids = _user_ids(base.workload.input_path)
    if limit is not None:
        user_ids = user_ids[:limit]

    output = base.experiment.output_dir / f"lsapp-all-users-{max_events}"
    output.mkdir(parents=True, exist_ok=True)
    winner_sets: Counter[str] = Counter()
    policy_wins: Counter[str] = Counter()
    policy_win_launches: Counter[str] = Counter()
    per_policy_regret: defaultdict[str, list[float]] = defaultdict(list)
    per_policy_penalty: defaultdict[str, list[float]] = defaultdict(list)
    policy_total_regret: defaultdict[str, float] = defaultdict(float)
    policy_total_latency: defaultdict[str, float] = defaultdict(float)
    policy_windowed_pages: defaultdict[str, Counter[int]] = defaultdict(Counter)
    policy_windowed_eligible: defaultdict[str, Counter[int]] = defaultdict(Counter)
    total_launches = 0
    rows: list[dict[str, object]] = []
    manifest_runs: list[dict[str, object]] = []

    payloads = [(base, user_id, max_events) for user_id in user_ids]
    executor: ProcessPoolExecutor | None = None
    results: Iterable[UserResult]
    try:
        if workers == 1:
            results = map(_simulate_user, payloads)
        else:
            executor = ProcessPoolExecutor(max_workers=workers)
            results = executor.map(_simulate_user, payloads)

        for index, (user_id, config, metrics, statistics) in enumerate(
            results, start=1
        ):
            if progress is not None:
                progress(index, len(user_ids), user_id)
            online = _online_metrics(metrics)
            minimum = min(item.total_simulated_latency for item in online.values())
            winners = tuple(
                sorted(
                    policy
                    for policy, item in online.items()
                    if math.isclose(
                        item.total_simulated_latency,
                        minimum,
                        rel_tol=1e-12,
                        abs_tol=1e-9,
                    )
                )
            )
            winner_key = "+".join(winners)
            winner_sets[winner_key] += 1
            launches = statistics.launches
            total_launches += launches
            for winner in winners:
                policy_wins[winner] += 1
                policy_win_launches[winner] += launches
            oracle_latency = min(
                item.total_simulated_latency
                for policy, item in metrics.items()
                if policy.startswith("oracle-")
            )
            rows.append(
                {
                    "user_id": user_id,
                    "launches": launches,
                    "unique_apps": statistics.unique_apps,
                    "winner": winner_key,
                    "winner_latency": minimum,
                    "oracle_latency": oracle_latency,
                    "winner_regret": minimum - oracle_latency,
                }
            )
            manifest_runs.append(
                {
                    "user_id": user_id,
                    "config_hash": config_hash(config),
                    "launches": launches,
                    "winners": winners,
                    "latencies": {
                        policy: item.total_simulated_latency
                        for policy, item in sorted(metrics.items())
                    },
                }
            )
            for policy, item in online.items():
                policy_total_latency[policy] += item.total_simulated_latency
                policy_total_regret[policy] += (
                    item.total_simulated_latency - oracle_latency
                )
                policy_windowed_pages[policy].update(item.windowed_refault_pages)
                policy_windowed_eligible[policy].update(
                    item.windowed_refault_eligible_pages
                )
                per_policy_regret[policy].append(
                    (item.total_simulated_latency - oracle_latency) / launches
                )
                per_policy_penalty[policy].append(
                    item.total_simulated_latency / launches
                )
    finally:
        if executor is not None:
            executor.shutdown()

    policy_summary = {
        policy: {
            "win_or_tie_users": policy_wins[policy],
            "win_or_tie_ratio": policy_wins[policy] / len(user_ids),
            "launch_weighted_win_or_tie_ratio": (
                policy_win_launches[policy] / total_launches
            ),
            "mean_penalty_per_launch": mean(per_policy_penalty[policy]),
            "mean_oracle_regret_per_launch": mean(per_policy_regret[policy]),
            "launch_weighted_penalty": (policy_total_latency[policy] / total_launches),
            "launch_weighted_oracle_regret": (
                policy_total_regret[policy] / total_launches
            ),
            "windowed_refault_pages": dict(
                sorted(policy_windowed_pages[policy].items())
            ),
            "windowed_refault_eligible_pages": dict(
                sorted(policy_windowed_eligible[policy].items())
            ),
            "windowed_refault_rates": {
                window: (
                    pages / policy_windowed_eligible[policy][window]
                    if policy_windowed_eligible[policy][window]
                    else None
                )
                for window, pages in sorted(policy_windowed_pages[policy].items())
            },
        }
        for policy in sorted(per_policy_penalty)
    }
    summary = {
        "users": len(user_ids),
        "workers": workers,
        "max_events_per_user": max_events,
        "total_launches": total_launches,
        "tie_users": sum(count for key, count in winner_sets.items() if "+" in key),
        "winner_sets": dict(sorted(winner_sets.items())),
        "policies": policy_summary,
    }
    (output / "winner-summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (output / "manifest.json").write_text(
        json.dumps(
            {
                "config": str(source_path),
                "max_events_per_user": max_events,
                "workers": workers,
                "runs": manifest_runs,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    with (output / "per-user-winners.csv").open(
        "w", newline="", encoding="utf-8"
    ) as destination:
        writer = csv.DictWriter(destination, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return output
