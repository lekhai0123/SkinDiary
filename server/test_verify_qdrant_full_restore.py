import hashlib
import json
from pathlib import Path

import pytest

import infra.verify_qdrant_full_restore as restore


def test_full_restore_refuses_before_creating_runtime_when_memory_is_low(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "source"
    backup = tmp_path / "backup"
    backup.mkdir()
    runtime = root / "infra" / "runtime"
    binary = root / "infra" / "runtime" / "qdrant" / "qdrant.exe"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"test binary placeholder")
    snapshot = backup / "full.snapshot"
    snapshot.write_bytes(b"synthetic full snapshot")
    (backup / "manifest.json").write_text(
        json.dumps({
            "qdrant": {
                "full_snapshot_file": "full.snapshot",
                "full_snapshot_sha256": hashlib.sha256(snapshot.read_bytes()).hexdigest(),
                "collections": [],
            }
        }),
        encoding="utf-8",
    )

    monkeypatch.setattr(restore, "ROOT", root)
    monkeypatch.setattr(restore, "QDRANT_BINARY", binary)
    monkeypatch.setattr(restore.psutil, "virtual_memory", lambda: type("Memory", (), {"available": 1024**3})())

    with pytest.raises(restore.InsufficientMemoryError) as error:
        restore.verify_full_restore(backup)

    assert error.value.available_mib == 1024
    assert error.value.required_mib == restore.DEFAULT_MIN_FREE_MEMORY_MIB == 2048
    assert list(runtime.glob("qdrant-full-restore-*")) == []
