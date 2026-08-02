"""LSApp CSV preprocessing and per-user launch trace loading."""

import csv
import gzip
import tarfile
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from io import TextIOWrapper
from itertools import chain
from pathlib import Path
from typing import IO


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


def _trace_files(input_path: Path, user_id: str) -> list[Path]:
    if input_path.is_file():
        return [input_path]
    preferred = input_path / f"{user_id}.csv"
    if preferred.is_file():
        return [preferred]
    files = sorted(
        path
        for pattern in ("*.csv", "*.tsv", "*.gz")
        for path in input_path.glob(pattern)
    )
    if not files:
        raise TraceFormatError(
            f"no CSV, TSV, or compressed trace found in {input_path}"
        )
    return files


@contextmanager
def _open_trace(path: Path) -> Iterator[IO[str]]:
    """Open CSV/TSV text, including LSApp's tar+gzip archive."""
    if tarfile.is_tarfile(path):
        with tarfile.open(path, "r:*") as archive:
            members = [member for member in archive.getmembers() if member.isfile()]
            if len(members) != 1:
                raise TraceFormatError(
                    f"{path} must contain exactly one trace file, found {len(members)}"
                )
            binary = archive.extractfile(members[0])
            if binary is None:
                raise TraceFormatError(f"could not read trace member from {path}")
            with TextIOWrapper(binary, encoding="utf-8", newline="") as text:
                yield text
        return
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8", newline="") as text:
            yield text
        return
    with path.open(newline="", encoding="utf-8") as text:
        yield text


def _reader(source: IO[str]) -> csv.DictReader[str]:
    header = source.readline()
    if not header:
        raise TraceFormatError("trace file is empty")
    delimiter = "\t" if "\t" in header else ","
    return csv.DictReader(chain((header,), source), delimiter=delimiter)


def _app_id(row: dict[str, str | None]) -> str:
    return (row.get("app_id") or row.get("app_name") or "").strip()


def load_lsapp_trace(
    input_path: str | Path,
    user_id: str,
    max_events: int,
    event_types: tuple[str, ...] = ("Opened",),
) -> tuple[LaunchRecord, ...]:
    """Load exactly one user's ordered launch records."""
    records: list[LaunchRecord] = []
    saw_other_user = False
    files = _trace_files(Path(input_path), user_id)
    allowed_events = set(event_types)
    for trace_path in files:
        with _open_trace(trace_path) as source:
            reader = _reader(source)
            if (
                reader.fieldnames is None
                or "timestamp" not in reader.fieldnames
                or not {
                    "app_id",
                    "app_name",
                }.intersection(reader.fieldnames)
            ):
                raise TraceFormatError(
                    f"{trace_path} must contain timestamp and an app_id or app_name "
                    "column"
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
                event_type = (row.get("event_type") or "").strip()
                if (
                    "event_type" in reader.fieldnames
                    and event_type not in allowed_events
                ):
                    continue
                app_id = _app_id(row)
                timestamp = (row.get("timestamp") or "").strip()
                if not app_id or not timestamp:
                    raise TraceFormatError(
                        f"empty timestamp or application name in {trace_path}"
                    )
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
    input_path: str | Path,
    output_path: str | Path,
    event_types: tuple[str, ...] = ("Opened",),
) -> tuple[Path, ...]:
    """Normalize raw LSApp rows into one ordered CSV file per user."""
    source_path = Path(input_path)
    files = _trace_files(source_path, "")
    if not files:
        raise TraceFormatError(f"no trace files found at {source_path}")
    allowed_events = set(event_types)
    users: defaultdict[str, list[LaunchRecord]] = defaultdict(list)
    for trace_path in files:
        with _open_trace(trace_path) as source:
            reader = _reader(source)
            if (
                reader.fieldnames is None
                or not {"timestamp", "user_id"}.issubset(reader.fieldnames)
                or not {"app_id", "app_name"}.intersection(reader.fieldnames)
            ):
                raise TraceFormatError(
                    f"raw file {trace_path} must contain user_id, timestamp, and "
                    "an app_id or app_name column"
                )
            for row in reader:
                event_type = (row.get("event_type") or "").strip()
                if (
                    "event_type" in reader.fieldnames
                    and event_type not in allowed_events
                ):
                    continue
                user_id = (row.get("user_id") or "").strip()
                app_id = _app_id(row)
                timestamp = (row.get("timestamp") or "").strip()
                if not user_id or not app_id or not timestamp:
                    raise TraceFormatError(f"empty required value in {trace_path}")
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
