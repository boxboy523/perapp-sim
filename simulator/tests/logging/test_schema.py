import json
from pathlib import Path

from jsonschema import Draft202012Validator

from simulator.runner import run_experiment


def test_python_event_log_matches_shared_json_schema(tmp_path: Path) -> None:
    source = Path("configs/default.toml").read_text(encoding="utf-8")
    source = source.replace('output_dir = "outputs"', f'output_dir = "{tmp_path}"')
    source = source.replace("max_events = 5000", "max_events = 1")
    source = source.replace("synthetic_app_count = 20", "synthetic_app_count = 2")
    config_path = tmp_path / "schema.toml"
    config_path.write_text(source, encoding="utf-8")
    run_directory = run_experiment(config_path)
    schema = json.loads(Path("schemas/event.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)

    for event_path in (run_directory / "events").glob("*.jsonl"):
        event = json.loads(event_path.read_text(encoding="utf-8").splitlines()[0])
        validator.validate(event)
