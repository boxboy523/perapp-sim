import csv
import json
from pathlib import Path

from simulator.multi_user import run_all_users


def test_all_users_writes_winner_summary_without_event_logs(tmp_path: Path) -> None:
    processed = tmp_path / "processed"
    processed.mkdir()
    (processed / "0.csv").write_text(
        "timestamp,app_id\n1,mail\n2,maps\n", encoding="utf-8"
    )
    (processed / "1.csv").write_text(
        "timestamp,app_id\n1,browser\n2,browser\n", encoding="utf-8"
    )
    config_path = tmp_path / "users.toml"
    config_path.write_text(
        f'''extends = "{Path("configs/default.toml").resolve()}"

[experiment]
name = "test-users"
output_dir = "{tmp_path}"

[workload]
source = "lsapp"
input_path = "{processed}"
user_id = "0"
max_events = 2
''',
        encoding="utf-8",
    )

    output = run_all_users(config_path, max_events=2, workers=2)
    summary = json.loads((output / "winner-summary.json").read_text())
    with (output / "per-user-winners.csv").open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))

    assert summary["users"] == 2
    assert summary["workers"] == 2
    assert summary["total_launches"] == 4
    assert sum(summary["winner_sets"].values()) == 2
    for policy in summary["policies"].values():
        assert "launch_weighted_penalty" in policy
        assert "launch_weighted_oracle_regret" in policy
        assert "launch_weighted_win_or_tie_ratio" in policy
        assert "windowed_refault_rates" in policy
    assert {row["user_id"] for row in rows} == {"0", "1"}
    assert (output / "manifest.json").is_file()
    assert not list(output.rglob("*.jsonl"))
