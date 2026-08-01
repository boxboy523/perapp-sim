"""Load and persist validated experiment configuration."""

import hashlib
import json
import tomllib
from pathlib import Path

from pydantic import ValidationError

from simulator.config.models import ExperimentConfig


class ConfigLoadError(ValueError):
    """Raised when a configuration file cannot be read or validated."""


def load_config(path: str | Path) -> ExperimentConfig:
    """Read a TOML file and return one immutable, validated configuration."""
    config_path = Path(path)
    try:
        raw_config = _load_raw_config(config_path, set())
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ConfigLoadError(
            f"could not read config {config_path}: {error}"
        ) from error

    try:
        return ExperimentConfig.model_validate(raw_config)
    except ValidationError as error:
        raise ConfigLoadError(f"invalid config {config_path}:\n{error}") from error


def _deep_merge(
    base: dict[str, object], override: dict[str, object]
) -> dict[str, object]:
    merged = dict(base)
    for key, value in override.items():
        existing = merged.get(key)
        if isinstance(existing, dict) and isinstance(value, dict):
            merged[key] = _deep_merge(existing, value)
        else:
            merged[key] = value
    return merged


def _load_raw_config(path: Path, loading: set[Path]) -> dict[str, object]:
    resolved = path.resolve()
    if resolved in loading:
        raise ConfigLoadError(f"cyclic config extends involving {path}")
    loading.add(resolved)
    with path.open("rb") as config_file:
        raw: dict[str, object] = tomllib.load(config_file)
    extends = raw.pop("extends", None)
    if extends is None:
        loading.remove(resolved)
        return raw
    if not isinstance(extends, str):
        raise ConfigLoadError("config extends must be a string path")
    parent = _load_raw_config(path.parent / extends, loading)
    loading.remove(resolved)
    return _deep_merge(parent, raw)


def resolved_config_json(config: ExperimentConfig) -> str:
    """Return stable, human-readable JSON for a resolved configuration."""
    data = config.model_dump(mode="json", by_alias=True)
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def resolved_config_schema_json() -> str:
    """Return the JSON Schema for resolved configuration files."""
    schema = ExperimentConfig.model_json_schema(by_alias=True)
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


def config_hash(config: ExperimentConfig, *, length: int = 12) -> str:
    """Hash the complete resolved configuration using canonical JSON."""
    if length <= 0 or length > 64:
        raise ValueError("hash length must be between 1 and 64")
    data = config.model_dump(mode="json", by_alias=True)
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:length]


def make_run_id(config: ExperimentConfig) -> str:
    """Build a stable run identifier from name, resolved config, and seed."""
    experiment = config.experiment
    return f"{experiment.name}-{config_hash(config)}-{experiment.seed}"


def write_resolved_config(config: ExperimentConfig, destination: str | Path) -> Path:
    """Write resolved configuration JSON, creating its parent directory."""
    output_path = Path(destination)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(resolved_config_json(config), encoding="utf-8")
    return output_path
