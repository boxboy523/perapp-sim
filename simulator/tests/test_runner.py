import json
from pathlib import Path

from simulator.runner import run_experiment


def test_run_writes_reproducible_event_log(tmp_path: Path) -> None:
    source = Path("configs/default.toml").read_text(encoding="utf-8")
    source = source.replace('output_dir = "outputs"', f'output_dir = "{tmp_path}"')
    source = source.replace("max_events = 5000", "max_events = 3")
    source = source.replace("synthetic_app_count = 20", "synthetic_app_count = 2")
    config_path = tmp_path / "quick.toml"
    config_path.write_text(source, encoding="utf-8")

    run_directory = run_experiment(config_path)
    event_path = run_directory / "events" / "lru.jsonl"
    first_log = event_path.read_text(encoding="utf-8")
    second_run_directory = run_experiment(config_path)

    assert run_directory == second_run_directory
    assert first_log == event_path.read_text(encoding="utf-8")
    assert len(first_log.splitlines()) == 3
    assert json.loads(first_log.splitlines()[0])["policy"] == "lru"
    assert (run_directory / "events" / "perapp.jsonl").is_file()
    assert (run_directory / "events" / "acclaim.jsonl").is_file()
    assert (run_directory / "events" / "2q.jsonl").is_file()
    assert (run_directory / "events" / "hierarchical.jsonl").is_file()
    assert (run_directory / "events" / "oracle-page.jsonl").is_file()
    shared_sequences = []
    for event_path in sorted((run_directory / "events").glob("*.jsonl")):
        shared_sequences.append(
            [
                (
                    event["step"],
                    event["launched_app"],
                    event["accessed_pages"],
                    event["required_pages"]["new_anon"],
                )
                for event in map(json.loads, event_path.read_text().splitlines())
            ]
        )
    assert all(sequence == shared_sequences[0] for sequence in shared_sequences[1:])
    assert (run_directory / "config.toml").is_file()
    assert (run_directory / "resolved-config.json").is_file()
    workload_statistics = json.loads(
        (run_directory / "workload-statistics.json").read_text(encoding="utf-8")
    )
    assert workload_statistics["launches"] == 3
    assert workload_statistics["source"] == "synthetic"
    assert (run_directory / "metrics" / "summary.json").is_file()
    assert (run_directory / "metrics" / "summary.csv").is_file()
    assert (run_directory / "plots" / "cumulative-latency.png").is_file()
    metrics = json.loads(
        (run_directory / "metrics" / "summary.json").read_text(encoding="utf-8")
    )
    assert {item["policy"] for item in metrics} == {
        "acclaim",
        "lru",
        "perapp",
        "perapp-old-first",
        "2q",
        "2q-old-first",
        "hierarchical",
        "oracle-page",
    }
    metadata = json.loads((run_directory / "metadata.json").read_text())
    assert metadata["seed"] == 42
