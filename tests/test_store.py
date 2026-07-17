import json
from datetime import datetime, timedelta, timezone

from jira_metrics import store
from jira_metrics.models import Finding, Severity, Snapshot

NOW = datetime(2026, 7, 17, tzinfo=timezone.utc)


def make_snapshot(run_at, key="A-1"):
    finding = Finding(
        key=key,
        project="APPSEC",
        summary="test finding",
        severity=Severity.HIGH,
        status="Open",
        is_open=True,
        created_at=run_at,
    )
    return Snapshot(run_at=run_at, findings=[finding])


def test_save_and_get_previous_snapshot(tmp_path):
    db_path = str(tmp_path / "snapshots.db")
    conn = store.init_db(db_path)

    older = make_snapshot(NOW - timedelta(days=7), key="A-old")
    newer = make_snapshot(NOW, key="A-new")

    store.save_snapshot(conn, older)
    store.save_snapshot(conn, newer)

    previous = store.get_previous_snapshot(conn, before=NOW)
    assert previous is not None
    assert previous.findings[0].key == "A-old"

    assert store.get_previous_snapshot(conn, before=NOW - timedelta(days=30)) is None


def test_get_snapshot_closest_to(tmp_path):
    db_path = str(tmp_path / "snapshots.db")
    conn = store.init_db(db_path)

    store.save_snapshot(conn, make_snapshot(NOW - timedelta(days=14), key="A-2w"))
    store.save_snapshot(conn, make_snapshot(NOW - timedelta(days=6), key="A-1w"))
    store.save_snapshot(conn, make_snapshot(NOW, key="A-now"))

    closest = store.get_snapshot_closest_to(conn, NOW - timedelta(days=7), exclude_run_at=NOW)
    assert closest.findings[0].key == "A-1w"


def test_export_json_snapshot_writes_timestamped_and_latest(tmp_path):
    snapshot_dir = str(tmp_path / "snapshots")
    snapshot = make_snapshot(NOW)

    path = store.export_json_snapshot(snapshot, snapshot_dir)

    with open(path) as f:
        data = json.load(f)
    assert data["findings"][0]["key"] == "A-1"

    with open(f"{snapshot_dir}/latest.json") as f:
        latest = json.load(f)
    assert latest == data


def test_list_snapshots_returns_sorted_run_ats(tmp_path):
    db_path = str(tmp_path / "snapshots.db")
    conn = store.init_db(db_path)

    store.save_snapshot(conn, make_snapshot(NOW, key="A-1"))
    store.save_snapshot(conn, make_snapshot(NOW - timedelta(days=7), key="A-2"))

    run_ats = store.list_snapshots(conn)
    assert run_ats == sorted(run_ats)
    assert len(run_ats) == 2
