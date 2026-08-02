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
from simulator.engine import SimulationEngine
from simulator.logging import write_event_log
from simulator.metrics import aggregate_metrics, write_metrics
from simulator.policies import (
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


def run_resolved_experiment(config: ExperimentConfig, source_path: str | Path) -> Path:
    """Run one already-resolved immutable experiment configuration."""
    source_path = Path(source_path)
    if config.workload.source == "synthetic":
        records = generate_synthetic_launch_records(config)
        app_ids = tuple(sorted({record.app_id for record in records}))
        profiles = generate_app_profiles_for_ids(
            config, app_ids, profile_frequencies(records)
        )
        events = generate_access_trace(config, profiles, records)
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
        events = generate_access_trace(config, profiles, records)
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
    results_by_policy = {}
    for policy_name in config.experiment.policies:
        policy: ReclaimPolicy
        if policy_name == "lru":
            policy = GlobalLruPolicy(config.policy.lru)
        elif policy_name == "perapp":
            policy = PerAppPolicy(config.policy.perapp)
        elif policy_name == "perapp-old-first":
            policy = PerAppOldFirstPolicy(config.policy.perapp_old_first)
        elif policy_name == "2q":
            policy = TwoQPolicy(config.policy.two_q)
        elif policy_name == "2q-old-first":
            policy = TwoQOldFirstPolicy(config.policy.two_q_old_first)
        elif policy_name == "hierarchical":
            policy = HierarchicalPolicy(config.policy.hierarchical, config.policy.two_q)
        elif policy_name == "oracle-app":
            policy = OracleAppPolicy(config.policy.oracle.decision_cost)
        elif policy_name == "oracle-page":
            policy = OraclePagePolicy(config.policy.oracle.decision_cost)
        else:
            raise ValueError(f"policy {policy_name!r} is not implemented")
        engine = SimulationEngine(config, profiles, policy)
        engine.prepare(events)
        results = []
        snapshots = []
        for event in events:
            results.append(engine.step(event))
            snapshots.append(deepcopy(engine.state))
        results_tuple = tuple(results)
        results_by_policy[policy.name] = results_tuple
        write_event_log(
            results_tuple,
            tuple(snapshots),
            run_directory / "events" / f"{policy.name}.jsonl",
            include_apps=config.logging.include_app_snapshots,
            snapshot_interval=config.logging.snapshot_interval_events,
        )
    metrics = aggregate_metrics(results_by_policy)
    write_metrics(metrics, results_by_policy, run_directory)
    return run_directory
