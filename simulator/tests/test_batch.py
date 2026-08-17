import json
from pathlib import Path

from simulator.batch import expand_sweep, run_batch, summarize_runs
from simulator.config import load_config, make_run_id


def test_extending_config_inherits_canonical_defaults() -> None:
    config = load_config("configs/quick.toml")

    assert config.workload.max_events == 50
    assert config.system.page_size_bytes == 4096
    assert config.policy.hierarchical.inactive_reclaim_mode == "whole_app"


def test_sweep_expands_cartesian_product_and_repetition_seeds() -> None:
    config = load_config("configs/experiments/cold-access.toml")

    expanded = expand_sweep(config)

    assert len(expanded) == 12
    assert {item.experiment.seed for item in expanded} == {42, 43, 44}
    assert {item.access.cold_access_rate for item in expanded} == {
        0.05,
        0.1,
        0.2,
        0.4,
    }
    assert len({make_run_id(item) for item in expanded}) == 12


def test_policy_sensitivity_sweep_controls_three_independent_variables() -> None:
    config = load_config("configs/experiments/perapp-old-first-sensitivity.toml")

    expanded = expand_sweep(config)

    assert len(expanded) == 81
    assert config.experiment.policies == (
        "perapp-old-first",
        "lru",
        "oracle-page",
    )
    assert {item.system.capacity_pages for item in expanded} == {
        250_000,
        375_000,
        500_000,
    }
    assert {item.app_profile.size_dispersion_sigma for item in expanded} == {
        0.1,
        0.5,
        1.0,
    }
    assert {item.app_profile.override_hot_ratio for item in expanded} == {
        0.1,
        0.3,
        0.5,
    }


def test_expanded_sensitivity_sweep_has_five_levels_and_ten_seeds() -> None:
    config = load_config(
        "configs/experiments/perapp-old-first-sensitivity-expanded.toml"
    )

    expanded = expand_sweep(config)

    assert len(expanded) == 1_250
    assert {item.experiment.seed for item in expanded} == set(range(42, 52))
    assert {item.access.hot_access_rate for item in expanded} == {0.5}
    assert {item.system.capacity_pages for item in expanded} == {
        125_000,
        218_750,
        312_500,
        406_250,
        500_000,
    }
    assert {item.app_profile.size_dispersion_sigma for item in expanded} == {
        0.1,
        0.3,
        0.5,
        0.75,
        1.0,
    }
    assert {item.app_profile.override_hot_ratio for item in expanded} == {
        0.1,
        0.2,
        0.3,
        0.4,
        0.5,
    }


def test_batch_writes_manifest_and_combined_summary(tmp_path: Path) -> None:
    config_path = tmp_path / "batch.toml"
    config_path.write_text(
        f'''extends = "{Path("configs/default.toml").resolve()}"

[experiment]
name = "tiny-sweep"
output_dir = "{tmp_path}"

[workload]
max_events = 2
synthetic_app_count = 2

[sweep]
repetitions = 1

[sweep.parameters]
"access.cold_access_rate" = [0.05, 0.10]
''',
        encoding="utf-8",
    )

    manifest_path = run_batch(config_path, workers=2)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    summary_json, summary_csv = summarize_runs(manifest_path.parent)

    assert len(manifest["runs"]) == 2
    assert manifest["workers"] == 2
    assert summary_json.is_file()
    assert summary_csv.is_file()
    summary = json.loads(summary_json.read_text(encoding="utf-8"))
    assert {row["sweep__access__cold_access_rate"] for row in summary} == {
        0.05,
        0.1,
    }

    stale_summary = manifest_path.parent / "stale-run" / "metrics" / "summary.json"
    stale_summary.parent.mkdir(parents=True)
    stale_summary.write_text('[{"policy": "stale"}]\n', encoding="utf-8")

    refreshed_json, _ = summarize_runs(manifest_path.parent)
    refreshed = json.loads(refreshed_json.read_text(encoding="utf-8"))

    assert all(row["policy"] != "stale" for row in refreshed)
    assert all(isinstance(row["seed"], int) for row in refreshed)
