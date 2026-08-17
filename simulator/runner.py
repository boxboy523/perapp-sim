"""Top-level orchestration for a deterministic synthetic simulation run."""

import json
import platform
import shutil
import socket
import subprocess
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

from simulator.config import (
    ExperimentConfig,
    config_hash,
    load_config,
    make_run_id,
    write_resolved_config,
)
from simulator.engine import LaunchResult, SimulationEngine
from simulator.logging import write_event_log
from simulator.metrics import PolicyMetrics, aggregate_metrics, write_metrics
from simulator.model import AppProfile, SimulationState
from simulator.policies import (
    AcclaimPolicy,
    GlobalLruPolicy,
    HierarchicalPolicy,
    OracleAppPolicy,
    OraclePagePolicy,
    PerAppOldFirstPolicy,
    PerAppPolicy,
    ReclaimPolicy,
    TwoQOldFirstPolicy,
    TwoQPolicy,
)
from simulator.workload import (
    LaunchAccessEvent,
    LaunchRecord,
    TraceStatistics,
    generate_access_trace,
    generate_app_profiles_for_ids,
    generate_synthetic_launch_records,
    load_lsapp_trace,
    profile_frequencies,
    trace_statistics,
)


def _git_commit() -> str | None:
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        check=False,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() if result.returncode == 0 else None


def run_experiment(config_path: str | Path) -> Path:
    """Load and run configured policies on one shared access trace."""
    source_path = Path(config_path)
    config = load_config(source_path)
    return run_resolved_experiment(config, source_path)


def _prepare_workload(
    config: ExperimentConfig,
) -> tuple[
    tuple[LaunchRecord, ...],
    dict[str, AppProfile],
    tuple[LaunchAccessEvent, ...],
]:
    if config.workload.source == "synthetic":
        records = generate_synthetic_launch_records(config)
    else:
        records = load_lsapp_trace(
            config.workload.input_path,
            config.workload.user_id,
            config.workload.max_events,
            config.workload.lsapp_event_types,
        )
    app_ids = tuple(sorted({record.app_id for record in records}))
    profiles = generate_app_profiles_for_ids(
        config, app_ids, profile_frequencies(records)
    )
    return records, profiles, generate_access_trace(config, profiles, records)


def _make_policy(config: ExperimentConfig, policy_name: str) -> ReclaimPolicy:
    if policy_name == "lru":
        return GlobalLruPolicy(config.policy.lru)
    if policy_name == "acclaim":
        return AcclaimPolicy(config.policy.lru, config.policy.acclaim)
    if policy_name == "perapp":
        return PerAppPolicy(config.policy.perapp)
    if policy_name == "perapp-old-first":
        return PerAppOldFirstPolicy(config.policy.perapp)
    if policy_name == "2q":
        return TwoQPolicy(config.policy.two_q)
    if policy_name == "2q-old-first":
        return TwoQOldFirstPolicy(config.policy.two_q)
    if policy_name == "hierarchical":
        return HierarchicalPolicy(config.policy.hierarchical, config.policy.two_q)
    if policy_name == "oracle-app":
        return OracleAppPolicy(config.policy.oracle.decision_cost)
    if policy_name == "oracle-page":
        return OraclePagePolicy(config.policy.oracle.decision_cost)
    raise ValueError(f"policy {policy_name!r} is not implemented")


def _execute_policy(
    config: ExperimentConfig,
    profiles: dict[str, AppProfile],
    events: tuple[LaunchAccessEvent, ...],
    policy_name: str,
    *,
    capture_snapshots: bool,
) -> tuple[tuple[LaunchResult, ...], tuple[SimulationState, ...]]:
    engine = SimulationEngine(config, profiles, _make_policy(config, policy_name))
    engine.prepare(events)
    results: list[LaunchResult] = []
    snapshots: list[SimulationState] = []
    for event in events:
        results.append(engine.step(event))
        if capture_snapshots:
            snapshots.append(deepcopy(engine.state))
    return tuple(results), tuple(snapshots)


def simulate_resolved_metrics(
    config: ExperimentConfig,
) -> tuple[dict[str, PolicyMetrics], TraceStatistics]:
    """Run policies without event logs or plots for aggregate experiments."""
    records, profiles, events = _prepare_workload(config)
    results_by_policy: dict[str, tuple[LaunchResult, ...]] = {}
    for policy_name in config.experiment.policies:
        results_by_policy[policy_name] = _execute_policy(
            config,
            profiles,
            events,
            policy_name,
            capture_snapshots=False,
        )[0]
    return aggregate_metrics(results_by_policy), trace_statistics(records)


def run_resolved_experiment(config: ExperimentConfig, source_path: str | Path) -> Path:
    """Run one already-resolved immutable experiment configuration."""
    source_path = Path(source_path)
    records, profiles, events = _prepare_workload(config)
    run_directory = config.experiment.output_dir / make_run_id(config)
    run_directory.mkdir(parents=True, exist_ok=True)
    statistics = trace_statistics(records)
    (run_directory / "workload-statistics.json").write_text(
        json.dumps(
            {
                "source": config.workload.source,
                "user_id": (
                    config.workload.user_id
                    if config.workload.source == "lsapp"
                    else None
                ),
                "launches": statistics.launches,
                "unique_apps": statistics.unique_apps,
                "first_timestamp": statistics.first_timestamp,
                "last_timestamp": statistics.last_timestamp,
                "app_launch_counts": statistics.app_launch_counts,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    shutil.copyfile(source_path, run_directory / "config.toml")
    write_resolved_config(config, run_directory / "resolved-config.json")
    metadata = {
        "seed": config.experiment.seed,
        "generated_at": datetime.now(UTC).isoformat(),
        "git_commit": _git_commit(),
        "python_version": platform.python_version(),
        "hostname": socket.gethostname(),
        "run_id": make_run_id(config),
        "config_hash": config_hash(config),
    }
    (run_directory / "metadata.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    results_by_policy: dict[str, tuple[LaunchResult, ...]] = {}
    for policy_name in config.experiment.policies:
        results, snapshots = _execute_policy(
            config,
            profiles,
            events,
            policy_name,
            capture_snapshots=True,
        )
        results_by_policy[policy_name] = results
        write_event_log(
            results,
            snapshots,
            run_directory / "events" / f"{policy_name}.jsonl",
            include_apps=config.logging.include_app_snapshots,
            snapshot_interval=config.logging.snapshot_interval_events,
        )
    metrics = aggregate_metrics(results_by_policy)
    write_metrics(metrics, results_by_policy, run_directory)
    return run_directory
