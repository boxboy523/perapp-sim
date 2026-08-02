import io
import tarfile
from pathlib import Path

import pytest

from simulator.workload import (
    TraceFormatError,
    load_lsapp_trace,
    preprocess_lsapp,
    trace_statistics,
)


def test_preprocess_and_load_keep_users_in_separate_timelines(tmp_path: Path) -> None:
    raw = tmp_path / "raw.csv"
    raw.write_text(
        "user_id,timestamp,app_id\n"
        "user-b,3,mail\n"
        "user-a,2,camera\n"
        "user-a,1,mail\n"
        "user-b,1,maps\n",
        encoding="utf-8",
    )
    processed = tmp_path / "processed"

    paths = preprocess_lsapp(raw, processed)
    records = load_lsapp_trace(processed, "user-a", 100)

    assert [path.name for path in paths] == ["user-a.csv", "user-b.csv"]
    assert [(record.timestamp, record.app_id) for record in records] == [
        (1.0, "mail"),
        (2.0, "camera"),
    ]


def test_loader_filters_user_column_without_merging_users(tmp_path: Path) -> None:
    source = tmp_path / "mixed.csv"
    source.write_text(
        "user_id,timestamp,app_id\nuser-a,1,a\nuser-b,2,b\n",
        encoding="utf-8",
    )

    records = load_lsapp_trace(source, "user-b", 10)

    assert len(records) == 1
    assert records[0].app_id == "b"


def test_loader_rejects_multiple_unscoped_files(tmp_path: Path) -> None:
    (tmp_path / "one.csv").write_text("timestamp,app_id\n1,a\n", encoding="utf-8")
    (tmp_path / "two.csv").write_text("timestamp,app_id\n2,b\n", encoding="utf-8")

    with pytest.raises(TraceFormatError, match="cannot be merged"):
        load_lsapp_trace(tmp_path, "user-a", 10)


def test_trace_statistics_report_frequency_and_span(tmp_path: Path) -> None:
    source = tmp_path / "user-a.csv"
    source.write_text("timestamp,app_id\n1,a\n2,b\n4,a\n", encoding="utf-8")

    stats = trace_statistics(load_lsapp_trace(source, "user-a", 10))

    assert stats.launches == 3
    assert stats.unique_apps == 2
    assert stats.last_timestamp - stats.first_timestamp == 3
    assert stats.app_launch_counts == {"a": 2, "b": 1}


def test_real_lsapp_tar_gzip_format_maps_app_name_and_filters_events(
    tmp_path: Path,
) -> None:
    archive = tmp_path / "lsapp.tsv.gz"
    contents = (
        b"user_id\tsession_id\ttimestamp\tapp_name\tevent_type\n"
        b"0\t1\t2018-01-16 06:01:05\tMail\tOpened\n"
        b"0\t1\t2018-01-16 06:01:06\tMail\tClosed\n"
        b"0\t1\t2018-01-16 06:01:07\tSearch\tUser Interaction\n"
        b"1\t2\t2018-01-16 06:01:08\tMaps\tOpened\n"
    )
    info = tarfile.TarInfo("lsapp.tsv")
    info.size = len(contents)
    with tarfile.open(archive, "w:gz") as output:
        output.addfile(info, io.BytesIO(contents))

    opened = load_lsapp_trace(archive, "0", 10)
    interactions = load_lsapp_trace(archive, "0", 10, ("User Interaction",))
    processed = preprocess_lsapp(archive, tmp_path / "processed")

    assert [record.app_id for record in opened] == ["Mail"]
    assert [record.app_id for record in interactions] == ["Search"]
    assert len(processed) == 2
    assert load_lsapp_trace(tmp_path / "processed", "1", 10)[0].app_id == "Maps"
