import json
import tomllib
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from simulator.config.loader import (
    ConfigLoadError,
    config_hash,
    load_config,
    make_run_id,
    resolved_config_json,
    resolved_config_schema_json,
    write_resolved_config,
)
from simulator.config.models import ExperimentConfig

DEFAULT_CONFIG = Path("configs/default.toml")


@pytest.fixture
def raw_config() -> dict[str, Any]:
    with DEFAULT_CONFIG.open("rb") as config_file:
        return tomllib.load(config_file)


def validate(raw_config: dict[str, Any]) -> ExperimentConfig:
    return ExperimentConfig.model_validate(raw_config)


def test_loads_canonical_config_and_derives_watermarks() -> None:
    config = load_config(DEFAULT_CONFIG)

    assert config.experiment.seed == 42
    assert config.policy.two_q.promotion_window_events == 20
    assert config.system.low_watermark_pages == 100_000
    assert config.system.high_watermark_pages == 200_000
    assert config.policy.acclaim.history_window_events == 10


def test_configuration_is_immutable() -> None:
    config = load_config(DEFAULT_CONFIG)

    with pytest.raises(ValidationError, match="frozen"):
        config.experiment.seed = 100


@pytest.mark.parametrize(
    ("section", "field", "value"),
    [
        ("system", "capacity_pages", -1),
        ("app_profile", "min_file_pages", -1),
        ("access", "cold_access_rate", 1.1),
        ("app_profile", "min_file_hot_ratio", -0.1),
        ("cost", "page_scan_cost", -0.1),
    ],
)
def test_rejects_out_of_range_numbers(
    raw_config: dict[str, Any], section: str, field: str, value: object
) -> None:
    raw_config[section][field] = value

    with pytest.raises(ValidationError):
        validate(raw_config)


@pytest.mark.parametrize(
    ("low", "high"),
    [(0.2, 0.2), (0.3, 0.2), (0.1, 1.0)],
)
def test_rejects_invalid_watermarks(
    raw_config: dict[str, Any], low: float, high: float
) -> None:
    raw_config["system"]["low_watermark_ratio"] = low
    raw_config["system"]["high_watermark_ratio"] = high

    with pytest.raises(ValidationError, match="watermarks"):
        validate(raw_config)


@pytest.mark.parametrize(
    ("minimum_field", "maximum_field"),
    [
        ("min_file_pages", "max_file_pages"),
        ("min_initial_anon_pages", "max_initial_anon_pages"),
        ("min_max_anon_pages", "max_max_anon_pages"),
        (
            "min_anon_growth_pages_per_second",
            "max_anon_growth_pages_per_second",
        ),
        ("min_file_hot_ratio", "max_file_hot_ratio"),
        ("min_anon_hot_ratio", "max_anon_hot_ratio"),
    ],
)
def test_rejects_reversed_profile_ranges(
    raw_config: dict[str, Any], minimum_field: str, maximum_field: str
) -> None:
    raw_config["app_profile"][minimum_field] = 1
    raw_config["app_profile"][maximum_field] = 0

    with pytest.raises(ValidationError, match="minimum"):
        validate(raw_config)


def test_rejects_initial_anon_larger_than_maximum(
    raw_config: dict[str, Any],
) -> None:
    raw_config["app_profile"]["max_initial_anon_pages"] = 120_001

    with pytest.raises(ValidationError, match="initial anon"):
        validate(raw_config)


def test_rejects_app_assignment_to_unknown_memory_pattern(
    raw_config: dict[str, Any],
) -> None:
    raw_config["app_profile"]["app_patterns"] = {"Mail": "missing"}

    with pytest.raises(ValidationError, match="unknown patterns"):
        validate(raw_config)


def test_rejects_unknown_policy(raw_config: dict[str, Any]) -> None:
    raw_config["experiment"]["policies"] = ["unknown"]

    with pytest.raises(ValidationError, match="literal_error"):
        validate(raw_config)


@pytest.mark.parametrize(
    ("mode", "allow_over_reclaim"),
    [("whole_app", False), ("partial", True)],
)
def test_rejects_inconsistent_whole_app_configuration(
    raw_config: dict[str, Any], mode: str, allow_over_reclaim: bool
) -> None:
    hierarchical = raw_config["policy"]["hierarchical"]
    hierarchical["inactive_reclaim_mode"] = mode
    hierarchical["allow_over_reclaim"] = allow_over_reclaim

    with pytest.raises(ValidationError, match="allow_over_reclaim"):
        validate(raw_config)


def test_rejects_unknown_oracle_variant(raw_config: dict[str, Any]) -> None:
    raw_config["policy"]["oracle"]["variant"] = "future"

    with pytest.raises(ValidationError, match="literal_error"):
        validate(raw_config)


def test_rejects_reversed_session_duration(raw_config: dict[str, Any]) -> None:
    raw_config["workload"]["session_duration_min_seconds"] = 601

    with pytest.raises(ValidationError, match="session duration"):
        validate(raw_config)


def test_rejects_output_directory_inside_input(raw_config: dict[str, Any]) -> None:
    raw_config["experiment"]["output_dir"] = "data/processed/lsapp/results"

    with pytest.raises(ValidationError, match="output directory"):
        validate(raw_config)


def test_rejects_unknown_fields(raw_config: dict[str, Any]) -> None:
    raw_config["system"]["capacity_page"] = 10

    with pytest.raises(ValidationError, match="extra_forbidden"):
        validate(raw_config)


@pytest.mark.parametrize("windows", [[5, 1], [1, 1], [0, 1], []])
def test_rejects_invalid_refault_windows(
    raw_config: dict[str, Any], windows: list[int]
) -> None:
    raw_config["metrics"]["refault_windows_events"] = windows

    with pytest.raises(ValidationError):
        validate(raw_config)


def test_rejects_controlled_profile_with_frequency_correlation(
    raw_config: dict[str, Any],
) -> None:
    raw_config["app_profile"]["controlled_profile_enabled"] = True
    raw_config["app_profile"]["frequency_size_correlation"] = 0.5

    with pytest.raises(ValidationError, match="controlled profiles"):
        validate(raw_config)


def test_load_error_includes_file_context(tmp_path: Path) -> None:
    invalid_path = tmp_path / "invalid.toml"
    invalid_path.write_text("not valid toml = [", encoding="utf-8")

    with pytest.raises(ConfigLoadError, match="could not read config"):
        load_config(invalid_path)


def test_resolved_config_preserves_toml_alias() -> None:
    resolved = json.loads(resolved_config_json(load_config(DEFAULT_CONFIG)))

    assert "2q" in resolved["policy"]
    assert "two_q" not in resolved["policy"]


def test_hash_and_run_id_are_stable(raw_config: dict[str, Any]) -> None:
    first = validate(raw_config)
    second = validate(deepcopy(raw_config))

    assert config_hash(first) == config_hash(second)
    assert make_run_id(first) == f"default-policy-comparison-{config_hash(first)}-42"


def test_hash_changes_with_resolved_configuration(raw_config: dict[str, Any]) -> None:
    original = validate(raw_config)
    raw_config["experiment"]["seed"] = 43

    assert config_hash(original) != config_hash(validate(raw_config))


def test_writes_resolved_configuration(tmp_path: Path) -> None:
    destination = tmp_path / "run" / "resolved-config.json"

    result = write_resolved_config(load_config(DEFAULT_CONFIG), destination)

    assert result == destination
    assert (
        json.loads(destination.read_text(encoding="utf-8"))["experiment"]["seed"] == 42
    )


def test_checked_in_schema_matches_model() -> None:
    checked_in = Path("schemas/resolved-config.schema.json").read_text(encoding="utf-8")

    assert checked_in == resolved_config_schema_json()
