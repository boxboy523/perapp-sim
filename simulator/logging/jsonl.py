"""JSONL output for completed launch events."""

import json
from pathlib import Path

from simulator.engine import LaunchResult
from simulator.model import SimulationState


def write_event_log(
    results: tuple[LaunchResult, ...],
    snapshots: tuple[SimulationState, ...],
    destination: str | Path,
    *,
    include_apps: bool,
    snapshot_interval: int = 1,
) -> Path:
    """Write launch results paired with their post-launch state snapshots."""
    if len(results) != len(snapshots):
        raise ValueError("each launch result requires one state snapshot")
    output_path = Path(destination)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as output:
        for result, state in zip(results, snapshots, strict=True):
            include_snapshot = include_apps and result.step % snapshot_interval == 0
            json.dump(result.to_dict(state, include_snapshot), output, sort_keys=True)
            output.write("\n")
    return output_path
