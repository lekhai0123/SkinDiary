"""Verify a Qdrant full-storage snapshot in an isolated temporary instance.

This never connects to the configured/production Qdrant endpoint. It starts the
bundled Qdrant binary on loopback with a fresh storage directory, compares the
restored collection set and point counts with the backup manifest, then stops
only the child process it started and removes its temporary directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import time

import httpx
import psutil


ROOT = Path(__file__).resolve().parents[1]
QDRANT_BINARY = ROOT / "infra" / "runtime" / "qdrant" / "qdrant.exe"
DEFAULT_MIN_FREE_MEMORY_MIB = 2048


class InsufficientMemoryError(RuntimeError):
    def __init__(self, available_mib: int, required_mib: int) -> None:
        super().__init__(
            f"Qdrant full restore requires at least {required_mib} MiB available RAM; "
            f"only {available_mib} MiB is available."
        )
        self.available_mib = available_mib
        self.required_mib = required_mib


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def verify_full_restore(
    backup_directory: Path,
    startup_timeout: float = 180.0,
    min_free_memory_mib: int = DEFAULT_MIN_FREE_MEMORY_MIB,
) -> dict:
    if min_free_memory_mib < 0:
        raise ValueError("Minimum free memory cannot be negative.")
    folder = backup_directory.resolve(strict=True)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    qdrant = manifest["qdrant"]
    snapshot = (folder / qdrant["full_snapshot_file"]).resolve(strict=True)
    if folder not in snapshot.parents:
        raise ValueError("Full snapshot path escapes the selected backup directory.")
    if sha256(snapshot) != qdrant["full_snapshot_sha256"]:
        raise ValueError("Full snapshot hash does not match the backup manifest.")
    if not QDRANT_BINARY.is_file():
        raise FileNotFoundError("Bundled Qdrant binary is missing.")

    available_mib = int(psutil.virtual_memory().available // (1024 * 1024))
    if available_mib < min_free_memory_mib:
        raise InsufficientMemoryError(available_mib, min_free_memory_mib)

    runtime = ROOT / "infra" / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    http_port, grpc_port = free_port(), free_port()
    while grpc_port == http_port:
        grpc_port = free_port()
    api_key = secrets.token_urlsafe(36)
    with tempfile.TemporaryDirectory(prefix="qdrant-full-restore-", dir=runtime) as temp_name:
        temp = Path(temp_name).resolve(strict=True)
        storage = temp / "storage"
        snapshots = temp / "snapshots"
        config = temp / "qdrant.yaml"
        stdout_path, stderr_path = temp / "stdout.log", temp / "stderr.log"
        config.write_text(
            "\n".join(
                (
                    "telemetry_disabled: true",
                    "storage:",
                    f"  storage_path: '{storage.as_posix()}'",
                    f"  snapshots_path: '{snapshots.as_posix()}'",
                    "service:",
                    "  host: 127.0.0.1",
                    f"  http_port: {http_port}",
                    f"  grpc_port: {grpc_port}",
                    f"  api_key: '{api_key}'",
                    "",
                )
            ),
            encoding="ascii",
        )

        process: subprocess.Popen | None = None
        try:
            with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                child_env = os.environ.copy()
                # Qdrant's environment variables override YAML configuration;
                # never inherit a user's storage path, port, or auth overrides.
                for key in tuple(child_env):
                    if key.upper().startswith("QDRANT__"):
                        child_env.pop(key)
                process = subprocess.Popen(
                    [
                        str(QDRANT_BINARY),
                        "--storage-snapshot",
                        str(snapshot),
                        "--config-path",
                        str(config),
                    ],
                    cwd=ROOT,
                    stdout=stdout,
                    stderr=stderr,
                    env=child_env,
                    creationflags=flags,
                )
                base_url = f"http://127.0.0.1:{http_port}"
                deadline = time.monotonic() + startup_timeout
                collections: list[dict] | None = None
                with httpx.Client(
                    base_url=base_url,
                    headers={"api-key": api_key},
                    timeout=httpx.Timeout(3.0, connect=1.0),
                ) as client:
                    while time.monotonic() < deadline:
                        if process.poll() is not None:
                            raise RuntimeError("Temporary Qdrant exited before becoming ready.")
                        try:
                            response = client.get("/collections")
                            response.raise_for_status()
                            body = response.json()
                            collections = body["result"]["collections"]
                            break
                        except (httpx.HTTPError, ValueError, KeyError, TypeError):
                            time.sleep(0.5)
                    if collections is None:
                        raise TimeoutError("Temporary Qdrant did not become ready in time.")

                    actual_names = {item["name"] for item in collections}
                    expected_items = qdrant["collections"]
                    expected_names = {item["name"] for item in expected_items}
                    if actual_names != expected_names:
                        raise RuntimeError("Restored collection names differ from the backup manifest.")

                    point_total = 0
                    for item in expected_items:
                        detail = client.get(f"/collections/{item['name']}")
                        detail.raise_for_status()
                        points = detail.json()["result"].get("points_count")
                        if type(points) is not int or points != item["points_count"]:
                            raise RuntimeError("Restored collection point count differs from the backup manifest.")
                        point_total += points
        finally:
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)

    version_result = subprocess.run(
        [str(QDRANT_BINARY), "--version"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    return {
        "restored": True,
        "qdrant_version": version_result.stdout.strip(),
        "collection_count": len(expected_items),
        "point_total": point_total,
        "production_qdrant_contacted": False,
        "temporary_process_stopped": True,
        "temporary_storage_removed": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup_directory", type=Path)
    parser.add_argument("--startup-timeout", type=float, default=180.0)
    parser.add_argument(
        "--min-free-memory-mib",
        type=int,
        default=DEFAULT_MIN_FREE_MEMORY_MIB,
        help="Refuse before starting temporary Qdrant if available RAM is below this value.",
    )
    args = parser.parse_args()
    try:
        result = verify_full_restore(
            args.backup_directory,
            args.startup_timeout,
            args.min_free_memory_mib,
        )
    except InsufficientMemoryError as exc:
        print(json.dumps({
            "restored": False,
            "error_type": type(exc).__name__,
            "available_memory_mib": exc.available_mib,
            "required_memory_mib": exc.required_mib,
        }))
        return 1
    except Exception as exc:
        print(json.dumps({"restored": False, "error_type": type(exc).__name__}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
