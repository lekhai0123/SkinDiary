"""Build and verify a source-only ZIP, optionally keeping it as a release artifact."""
from __future__ import annotations

import hashlib
import argparse
import os
from pathlib import Path, PurePosixPath
import re
import socket
import subprocess
import sys
import tempfile
import time
import zipfile

import httpx


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'BACKEND-SOURCE-MANIFEST-2026-10-21.md'


def manifest_entries() -> list[tuple[str, str]]:
    text = MANIFEST.read_text(encoding='utf-8')
    entries = re.findall(r'^\| `([^`]+)` \| `([0-9a-f]{64})` \|$', text, re.M)
    if not entries:
        raise ValueError('Source manifest has no file entries.')
    names = [name for name, _ in entries]
    if len(names) != len(set(names)):
        raise ValueError('Source manifest contains duplicate paths.')
    for name, _ in entries:
        path = PurePosixPath(name)
        if path.is_absolute() or '..' in path.parts or '\\' in name:
            raise ValueError('Source manifest contains an unsafe path.')
    return entries


def digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            hasher.update(block)
    return hasher.hexdigest()


def _write_bundle(archive: Path, root: Path, entries: list[tuple[str, str]]) -> None:
    archive.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        package_entries = [name for name, _ in entries] + [MANIFEST.name]
        for name in package_entries:
            item = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            item.compress_type = zipfile.ZIP_DEFLATED
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            source = MANIFEST if name == MANIFEST.name else root / Path(*PurePosixPath(name).parts)
            bundle.writestr(item, source.read_bytes(), compresslevel=9)


def verify(archive_output: Path | None = None) -> dict:
    entries = manifest_entries()
    root = ROOT.resolve()
    for name, expected in entries:
        source = (root / Path(*PurePosixPath(name).parts)).resolve()
        if root not in source.parents or not source.is_file():
            raise ValueError(f'Manifest path is missing or escapes the workspace: {name}')
        if digest(source) != expected:
            raise ValueError(f'Source hash mismatch: {name}')

    if archive_output is not None:
        archive_output = archive_output.expanduser().resolve()
        if archive_output == root or root in archive_output.parents:
            raise ValueError('Persistent source bundle must be outside the backend source tree.')
        if archive_output.exists():
            raise FileExistsError(f'Refusing to overwrite existing release artifact: {archive_output}')

    with tempfile.TemporaryDirectory(prefix='datn-source-bundle-verify-') as temporary:
        temporary_root = Path(temporary)
        archive = archive_output or temporary_root / 'backend-source.zip'
        extracted = temporary_root / 'extracted'
        extracted.mkdir()
        _write_bundle(archive, root, entries)
        with zipfile.ZipFile(archive) as bundle:
            expected_names = {name for name, _ in entries} | {MANIFEST.name}
            if set(bundle.namelist()) != expected_names:
                raise ValueError('ZIP contents do not exactly match the source manifest.')
            bundle.extractall(extracted)
        for name, expected in entries:
            if digest(extracted / Path(*PurePosixPath(name).parts)) != expected:
                raise ValueError(f'Extracted hash mismatch: {name}')
        if (extracted / MANIFEST.name).read_bytes() != MANIFEST.read_bytes():
            raise ValueError('Bundled source manifest does not match the verified manifest.')

        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            port = listener.getsockname()[1]
        env = {key: os.environ[key] for key in (
            'PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'LOCALAPPDATA', 'APPDATA', 'USERPROFILE'
        ) if key in os.environ}
        env['PYTHONNOUSERSITE'] = '1'
        env['PYTHONPATH'] = str(extracted)
        process = subprocess.Popen(
            [sys.executable, '-m', 'uvicorn', 'app:app', '--host', '127.0.0.1',
             '--port', str(port), '--no-access-log'],
            cwd=extracted, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        try:
            response = None
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError(f'Extracted API exited with status {process.returncode}.')
                try:
                    response = httpx.get(f'http://127.0.0.1:{port}/api/health', timeout=2)
                    if response.status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.25)
            if response is None or response.status_code != 200:
                raise RuntimeError('Extracted API health did not return HTTP 200.')
            health = response.json()
            if health.get('chat_ready') is not False or health.get('kb_ready') is not False:
                raise RuntimeError('Extracted API did not fail closed without runtime state.')
            return {
                'verified': True,
                'files': len(entries),
                'archive_entries': len(entries) + 1,
                'zip_bytes': archive.stat().st_size,
                'zip_sha256': digest(archive) if archive_output is not None else None,
                'archive': str(archive_output) if archive_output is not None else None,
                'hashes_match': True,
                'api_health': response.status_code,
                'chat_ready': health['chat_ready'],
                'kb_ready': health['kb_ready'],
                'temporary_cleanup': 'automatic',
            }
        finally:
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='Keep the verified ZIP at this path (must be outside the source tree).')
    args = parser.parse_args()
    import json
    print(json.dumps(verify(args.output), ensure_ascii=False))
