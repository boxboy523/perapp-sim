"""Aggregate policy results into comparable raw and latency metrics."""

import csv
import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from simulator.engine import LaunchResult


@dataclass(frozen=True)
class PolicyMetrics:
    policy: str
    total_launches: int
    total_scanned_pages: int
    total_reclaimed_pages: int
    total_over_reclaim_pages: int
    total_refault_pages: int
    hot_refault_pages: int
    cold_refault_pages: int
    file_refault_pages: int
    anon_refault_pages: int
    total_reclaim_latency: float
    total_refault_latency: float
    total_simulated_latency: float
    average_launch_penalty: float
    p50_launch_penalty: float
    p95_launch_penalty: float
    p99_launch_penalty: float
    windowed_refault_pages: dict[int, int]
    windowed_refault_eligible_pages: dict[int, int]
    windowed_refault_rates: dict[int, float | None]
    oracle_regret: float | None = None


def aggregate_metrics(
    results_by_policy: dict[str, tuple[LaunchResult, ...]],
) -> dict[str, PolicyMetrics]:
    metrics: dict[str, PolicyMetrics] = {}
    for policy, results in results_by_policy.items():
        penalties = np.asarray(
            [result.reclaim_latency + result.refault_latency for result in results],
            dtype=np.float64,
        )
        windows = results[0].refault_windows_events if results else ()
        final_step = results[-1].step if results else -1
        windowed_pages = {
            window: sum(
                match.pages
                for result in results
                for match in result.refault_matches
                if match.eviction_step <= final_step - window
                and match.distance_events <= window
            )
            for window in windows
        }
        eligible_pages = {
            window: sum(
                result.reclaim.reclaimed_pages
                for result in results
                if result.step <= final_step - window
            )
            for window in windows
        }
        metrics[policy] = PolicyMetrics(
            policy=policy,
            total_launches=len(results),
            total_scanned_pages=sum(result.reclaim.scanned_pages for result in results),
            total_reclaimed_pages=sum(
                result.reclaim.reclaimed_pages for result in results
            ),
            total_over_reclaim_pages=sum(
                result.reclaim.over_reclaim_pages for result in results
            ),
            total_refault_pages=sum(
                result.required_file_refault + result.required_anon_refault
                for result in results
            ),
            hot_refault_pages=sum(result.hot_refault_pages for result in results),
            cold_refault_pages=sum(result.cold_refault_pages for result in results),
            file_refault_pages=sum(result.required_file_refault for result in results),
            anon_refault_pages=sum(result.required_anon_refault for result in results),
            total_reclaim_latency=sum(result.reclaim_latency for result in results),
            total_refault_latency=sum(result.refault_latency for result in results),
            total_simulated_latency=float(penalties.sum()),
            average_launch_penalty=float(penalties.mean()) if len(penalties) else 0.0,
            p50_launch_penalty=float(np.percentile(penalties, 50))
            if len(penalties)
            else 0.0,
            p95_launch_penalty=float(np.percentile(penalties, 95))
            if len(penalties)
            else 0.0,
            p99_launch_penalty=float(np.percentile(penalties, 99))
            if len(penalties)
            else 0.0,
            windowed_refault_pages=windowed_pages,
            windowed_refault_eligible_pages=eligible_pages,
            windowed_refault_rates={
                window: (
                    windowed_pages[window] / eligible_pages[window]
                    if eligible_pages[window]
                    else None
                )
                for window in windows
            },
        )
    oracle = min(
        (item for name, item in metrics.items() if name.startswith("oracle-")),
        key=lambda item: item.total_simulated_latency,
        default=None,
    )
    if oracle is not None:
        metrics = {
            name: replace(
                item,
                oracle_regret=item.total_simulated_latency
                - oracle.total_simulated_latency,
            )
            for name, item in metrics.items()
        }
    return metrics


def write_metrics(
    metrics: dict[str, PolicyMetrics],
    results_by_policy: dict[str, tuple[LaunchResult, ...]],
    output_directory: str | Path,
) -> None:
    output = Path(output_directory)
    metrics_directory = output / "metrics"
    plots_directory = output / "plots"
    metrics_directory.mkdir(parents=True, exist_ok=True)
    plots_directory.mkdir(parents=True, exist_ok=True)
    rows = [asdict(metrics[name]) for name in sorted(metrics)]
    (metrics_directory / "summary.json").write_text(
        json.dumps(rows, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    with (metrics_directory / "summary.csv").open(
        "w", newline="", encoding="utf-8"
    ) as output_csv:
        writer = csv.DictWriter(output_csv, fieldnames=list(rows[0]) if rows else [])
        writer.writeheader()
        writer.writerows(rows)

    figure, axis = plt.subplots(figsize=(10, 5))
    for policy, results in sorted(results_by_policy.items()):
        cumulative = np.cumsum(
            [result.reclaim_latency + result.refault_latency for result in results]
        )
        axis.plot(cumulative, label=policy)
    axis.set_xlabel("Launch step")
    axis.set_ylabel("Cumulative simulated latency")
    axis.legend()
    figure.tight_layout()
    figure.savefig(plots_directory / "cumulative-latency.png", dpi=150)
    plt.close(figure)
