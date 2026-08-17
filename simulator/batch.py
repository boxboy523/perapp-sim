"""Cartesian parameter sweep expansion and batch execution."""

import csv
import json
from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
from typing import Any

from simulator.config import ExperimentConfig, load_config, make_run_id
from simulator.runner import run_resolved_experiment

BatchProgressCallback = Callable[[int, int, str], None]


def _set_path(data: dict[str, Any], dotted_path: str, value: object) -> None:
    parts = dotted_path.split(".")
    current = data
    for part in parts[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            raise ValueError(f"unknown sweep parameter {dotted_path!r}")
        current = child
    leaf = parts[-1]
    if leaf not in current:
        raise ValueError(f"unknown sweep parameter {dotted_path!r}")
    current[leaf] = value


def expand_sweep(config: ExperimentConfig) -> tuple[ExperimentConfig, ...]:
    """Expand every parameter combination and repetition into validated configs."""
    if config.sweep is None:
        raise ValueError("batch configuration requires a [sweep] section")
    parameter_names = tuple(sorted(config.sweep.parameters))
    value_sets = [config.sweep.parameters[name] for name in parameter_names]
    if any(not values for values in value_sets):
        raise ValueError("sweep parameter value lists must not be empty")
    expanded: list[ExperimentConfig] = []
    for values in product(*value_sets):
        for repetition in range(config.sweep.repetitions):
            data = config.model_dump(mode="python", by_alias=True)
            for name, value in zip(parameter_names, values, strict=True):
                _set_path(data, name, value)
            data["experiment"]["seed"] = config.experiment.seed + repetition
            data["experiment"]["output_dir"] = str(
                config.experiment.output_dir / config.experiment.name
            )
            expanded.append(ExperimentConfig.model_validate(data))
    return tuple(expanded)


def _run_batch_config(payload: tuple[ExperimentConfig, Path]) -> Path:
    config, source_path = payload
    return run_resolved_experiment(config, source_path)


def run_batch(
    config_path: str | Path,
    *,
    workers: int = 1,
    progress: BatchProgressCallback | None = None,
) -> Path:
    """Execute a validated sweep and save its stable manifest."""
    if workers <= 0:
        raise ValueError("workers must be positive")
    source_path = Path(config_path).resolve()
    base = load_config(source_path)
    configs = expand_sweep(base)
    experiment_directory = base.experiment.output_dir / base.experiment.name
    experiment_directory.mkdir(parents=True, exist_ok=True)
    payloads = [(config, source_path) for config in configs]
    executor: ProcessPoolExecutor | None = None
    results: Iterable[Path]
    runs = []
    try:
        if workers == 1:
            results = map(_run_batch_config, payloads)
        else:
            executor = ProcessPoolExecutor(max_workers=workers)
            results = executor.map(_run_batch_config, payloads)
        for index, (config, run_directory) in enumerate(
            zip(configs, results, strict=True), start=1
        ):
            run_id = make_run_id(config)
            if progress is not None:
                progress(index, len(configs), run_id)
            runs.append(
                {
                    "run_id": run_id,
                    "seed": config.experiment.seed,
                    "directory": str(run_directory),
                    "config": config.model_dump(mode="json", by_alias=True),
                }
            )
    finally:
        if executor is not None:
            executor.shutdown()
    manifest = {
        "experiment": base.experiment.name,
        "workers": workers,
        "runs": runs,
    }
    manifest_path = experiment_directory / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest_path


def summarize_runs(output_directory: str | Path) -> tuple[Path, Path]:
    """Combine per-run policy summaries below an experiment directory."""
    root = Path(output_directory)
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        raise ValueError(f"batch manifest not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_runs = manifest.get("runs")
    if not isinstance(manifest_runs, list) or not manifest_runs:
        raise ValueError(f"batch manifest contains no runs: {manifest_path}")
    run_metadata = {
        run["run_id"]: run
        for run in manifest_runs
        if isinstance(run, dict) and isinstance(run.get("run_id"), str)
    }
    if len(run_metadata) != len(manifest_runs):
        raise ValueError(
            f"batch manifest contains invalid or duplicate runs: {manifest_path}"
        )
    rows: list[dict[str, object]] = []
    for run_id, run in run_metadata.items():
        summary_path = root / run_id / "metrics" / "summary.json"
        if not summary_path.is_file():
            raise ValueError(f"run summary not found: {summary_path}")
        config = run.get("config", {})
        sweep_values: dict[str, object] = {}
        if isinstance(config, dict):
            sweep = config.get("sweep")
            parameters = sweep.get("parameters", {}) if isinstance(sweep, dict) else {}
            if isinstance(parameters, dict):
                for name in sorted(parameters):
                    sweep_values[f"sweep__{name.replace('.', '__')}"] = _get_path(
                        config, name
                    )
        entries = json.loads(summary_path.read_text(encoding="utf-8"))
        for entry in entries:
            rows.append(
                {
                    "run_id": run_id,
                    "seed": run.get("seed"),
                    **sweep_values,
                    **entry,
                }
            )
    if not rows:
        raise ValueError(f"no run summaries found below {root}")
    json_path = root / "summary.json"
    csv_path = root / "summary.csv"
    json_path.write_text(
        json.dumps(rows, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    with csv_path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return json_path, csv_path


def _get_path(data: dict[str, object], dotted_path: str) -> object:
    current: object = data
    for part in dotted_path.split("."):
        if not isinstance(current, dict) or part not in current:
            raise ValueError(
                f"manifest config is missing sweep parameter {dotted_path!r}"
            )
        current = current[part]
    return current
