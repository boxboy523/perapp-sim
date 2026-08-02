"""Generate the bundled educational playground with the real Python simulator."""

import json
import shutil
import subprocess
from pathlib import Path

from simulator.runner import run_experiment


def main() -> None:
    run_directory = run_experiment("configs/playground.toml")
    destination = Path("web/public/examples/playground")
    destination.mkdir(parents=True, exist_ok=True)
    policies = []
    for event_path in sorted((run_directory / "events").glob("*.jsonl")):
        shutil.copyfile(event_path, destination / event_path.name)
        policies.append(event_path.stem)
    resolved_config = json.loads(
        (run_directory / "resolved-config.json").read_text(encoding="utf-8")
    )
    (destination / "resolved-config.json").write_text(
        json.dumps(resolved_config, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (destination / "manifest.json").write_text(
        json.dumps(
            {
                "config": "resolved-config.json",
                "events": [f"{policy}.jsonl" for policy in policies],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    subprocess.run(
        [
            "npm",
            "exec",
            "prettier",
            "--",
            "--write",
            str(destination / "resolved-config.json"),
        ],
        check=True,
    )


if __name__ == "__main__":
    main()
