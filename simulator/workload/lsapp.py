"""LSApp CSV preprocessing and per-user launch trace loading."""

import csv
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


class TraceFormatError(ValueError):
    """Raised when LSApp input is malformed or mixes users."""


@dataclass(frozen=True)
class LaunchRecord:
    timestamp: float
    app_id: str


@dataclass(frozen=True)
class TraceStatistics:
    launches: int
    unique_apps: int
    first_timestamp: float
    last_timestamp: float
    app_launch_counts: dict[str, int]


def _timestamp(value: str) -> float:
    try:
        return float(value)
    except ValueError:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError as error:
            raise TraceFormatError(f"invalid timestamp {value!r}") from error


def _csv_files(input_path: Path, user_id: str) -> list[Path]:
    if input_path.is_file():
        return [input_path]
    preferred = input_path / f"{user_id}.csv"
    if preferred.is_file():
        return [preferred]
    files = sorted(input_path.glob("*.csv"))
    if not files:
        raise TraceFormatError(f"no CSV files found in {input_path}")
    return files


def load_lsapp_trace(
    input_path: str | Path, user_id: str, max_events: int
) -> tuple[LaunchRecord, ...]:
    """Load exactly one user's ordered launch records."""
    records: list[LaunchRecord] = []
    saw_other_user = False
    files = _csv_files(Path(input_path), user_id)
    for csv_path in files:
        with csv_path.open(newline="", encoding="utf-8") as source:
            reader = csv.DictReader(source)
            if reader.fieldnames is None or not {"timestamp", "app_id"}.issubset(
                reader.fieldnames
            ):
                raise TraceFormatError(
                    f"{csv_path} must contain timestamp and app_id columns"
                )
            if "user_id" not in reader.fieldnames and len(files) > 1:
                raise TraceFormatError(
                    "multiple unscoped CSV files cannot be merged into one user trace"
                )
            for row in reader:
                row_user = row.get("user_id")
                if row_user and row_user != user_id:
                    saw_other_user = True
                    continue
                app_id = (row.get("app_id") or "").strip()
                timestamp = (row.get("timestamp") or "").strip()
                if not app_id or not timestamp:
                    raise TraceFormatError(f"empty timestamp or app_id in {csv_path}")
                records.append(LaunchRecord(_timestamp(timestamp), app_id))
    if not records:
        suffix = " (other users were present)" if saw_other_user else ""
        raise TraceFormatError(f"no records for user {user_id}{suffix}")
    records.sort(key=lambda record: record.timestamp)
    return tuple(records[:max_events])


def trace_statistics(records: tuple[LaunchRecord, ...]) -> TraceStatistics:
    if not records:
        raise ValueError("cannot summarize an empty trace")
    counts = Counter(record.app_id for record in records)
    return TraceStatistics(
        launches=len(records),
        unique_apps=len(counts),
        first_timestamp=records[0].timestamp,
        last_timestamp=records[-1].timestamp,
        app_launch_counts=dict(sorted(counts.items())),
    )


def preprocess_lsapp(
    input_path: str | Path, output_path: str | Path
) -> tuple[Path, ...]:
    """Normalize raw CSV rows into one ordered CSV file per user."""
    source_path = Path(input_path)
    files = (
        [source_path] if source_path.is_file() else sorted(source_path.glob("*.csv"))
    )
    if not files:
        raise TraceFormatError(f"no CSV files found at {source_path}")
    users: defaultdict[str, list[LaunchRecord]] = defaultdict(list)
    for csv_path in files:
        with csv_path.open(newline="", encoding="utf-8") as source:
            reader = csv.DictReader(source)
            if reader.fieldnames is None or not {
                "timestamp",
                "app_id",
                "user_id",
            }.issubset(reader.fieldnames):
                raise TraceFormatError(
                    f"raw file {csv_path} must contain user_id, timestamp, app_id"
                )
            for row in reader:
                user_id = (row.get("user_id") or "").strip()
                app_id = (row.get("app_id") or "").strip()
                timestamp = (row.get("timestamp") or "").strip()
                if not user_id or not app_id or not timestamp:
                    raise TraceFormatError(f"empty required value in {csv_path}")
                users[user_id].append(LaunchRecord(_timestamp(timestamp), app_id))
    destination = Path(output_path)
    destination.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for user_id, records in sorted(users.items()):
        path = destination / f"{user_id}.csv"
        with path.open("w", newline="", encoding="utf-8") as output:
            writer = csv.writer(output)
            writer.writerow(("timestamp", "app_id"))
            for record in sorted(records, key=lambda item: item.timestamp):
                writer.writerow((record.timestamp, record.app_id))
        written.append(path)
    return tuple(written)
