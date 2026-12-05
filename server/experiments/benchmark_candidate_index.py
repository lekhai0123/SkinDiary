"""Measure full-candidate embedding and Qdrant upsert into a disposable collection.

The candidate is read from PostgreSQL in a read-only transaction. It is not QA
validated; this engineering benchmark bypasses the publication gate only to
write into a fresh, random temporary collection, which is always deleted.
Nothing is activated or persisted back to PostgreSQL.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import NAMESPACE_URL, uuid4, uuid5

import httpx

try:
    import psutil
except ImportError:
    psutil = None

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def load_candidate(version: str):
    # Importing app.py with a DATABASE_URL runs startup migration hooks. Load
    # its types before importing local configuration, then restore the DSN.
    inherited_dsn = os.environ.pop("DATABASE_URL", None)
    try:
        from app import Chunk, Knowledge
        from vector_store import QdrantKnowledge
    finally:
        if inherited_dsn is not None:
            os.environ["DATABASE_URL"] = inherited_dsn

    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    from admin_store import AdminStore
    from kb_release import build_candidate

    store = AdminStore(os.environ["DATABASE_URL"])
    with store.connect() as db:
        db.execute("SET TRANSACTION READ ONLY")
        active_jobs = db.execute(
            "SELECT count(*) FROM tac_vu_nhap_tai_lieu WHERE trang_thai IN ('dang_xu_ly','cho_xu_ly')"
        ).fetchone()[0]
        if active_jobs:
            raise RuntimeError("Benchmark is refused while document-ingestion jobs are active.")
        body, manifest = build_candidate(db, version)
    if manifest.get("qa_validated") is not False or manifest.get("retrieval_threshold") is not None:
        raise ValueError("Benchmark expects a non-QA-validated candidate.")
    chunks = [Chunk.model_validate_json(line) for line in body.splitlines() if line.strip()]
    if len(chunks) != manifest.get("chunk_count") or not chunks:
        raise ValueError("Candidate chunk count does not match its manifest.")
    kb = Knowledge(
        chunks=chunks,
        version=version,
        validated=False,
        threshold=None,
        embedding_model=manifest["embedding_model"],
        embedding_dim=manifest["embedding_dim"],
    )
    return kb, manifest, QdrantKnowledge(kb)


def gpu_memory_mib() -> int | None:
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=3,
            check=True,
        )
        return int(result.stdout.splitlines()[0].strip())
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


async def benchmark(version: str) -> dict:
    kb, manifest, retriever = load_candidate(version)
    retriever.collection = "benchmark_" + uuid4().hex[:20]
    process = psutil.Process() if psutil else None
    rss_after_candidate_mib = process.memory_info().rss / (1024 * 1024) if process else None
    peak_rss_mib = rss_after_candidate_mib
    async with httpx.AsyncClient(timeout=5, headers=retriever.headers) as client:
        embedding = await client.get(retriever.embedding_url.removesuffix("/v1") + "/health")
        embedding.raise_for_status()
        identity = embedding.json()
        if (identity.get("model"), identity.get("revision"), identity.get("dimension")) != (
            retriever.model,
            "5617a9f61b028005a4858fdac845db406aefb181",
            retriever.dim,
        ):
            raise RuntimeError("Embedding service identity does not match the candidate.")
        listing = await client.get(f"{retriever.url}/collections")
        listing.raise_for_status()
        names = {item["name"] for item in listing.json()["result"]["collections"]}
        if retriever.collection in names:
            raise RuntimeError("Generated temporary benchmark collection already exists.")
    create_started = time.perf_counter()
    await retriever.ensure_collection()
    collection_create_seconds = time.perf_counter() - create_started

    started = time.perf_counter()
    embedding_seconds = 0.0
    upsert_seconds = 0.0
    points_written = 0
    peak_batch_size = 0
    baseline_gpu = gpu_memory_mib()
    try:
        async with (
            httpx.AsyncClient(timeout=90) as embedding_client,
            httpx.AsyncClient(timeout=60, headers=retriever.headers) as qdrant_client,
        ):
            for offset in range(0, len(kb.chunks), 8):
                batch = kb.chunks[offset : offset + 8]
                peak_batch_size = max(peak_batch_size, len(batch))
                embed_started = time.perf_counter()
                vectors = await retriever.vector_batch(
                    [chunk.title + "\n" + chunk.text for chunk in batch], embedding_client
                )
                embedding_seconds += time.perf_counter() - embed_started

                points = []
                for chunk, vector in zip(batch, vectors, strict=True):
                    payload = chunk.model_dump(mode="json") | {"kb_version": version}
                    points.append(
                        {
                            "id": str(uuid5(NAMESPACE_URL, version + ":" + chunk.id)),
                            "vector": vector,
                            "payload": payload,
                        }
                    )
                upsert_started = time.perf_counter()
                response = await qdrant_client.put(
                    f"{retriever.url}/collections/{retriever.collection}/points?wait=true",
                    json={"points": points},
                )
                response.raise_for_status()
                upsert_seconds += time.perf_counter() - upsert_started
                points_written += len(points)
                if process:
                    peak_rss_mib = max(peak_rss_mib or 0, process.memory_info().rss / (1024 * 1024))

        async with httpx.AsyncClient(timeout=30, headers=retriever.headers) as client:
            response = await client.post(
                f"{retriever.url}/collections/{retriever.collection}/points/count",
                json={"exact": True},
            )
            response.raise_for_status()
            verified_count = response.json()["result"]["count"]
        if verified_count != len(kb.chunks) or points_written != len(kb.chunks):
            raise RuntimeError("Temporary Qdrant point count does not match candidate.")

        indexing_seconds = time.perf_counter() - started
        total_seconds = collection_create_seconds + indexing_seconds
        return {
            "version": version,
            "candidate_sha256": manifest["kb_sha256"],
            "chunk_count": len(kb.chunks),
            "qa_validated": manifest["qa_validated"],
            "collection_create_seconds": round(collection_create_seconds, 3),
            "embedding_seconds": round(embedding_seconds, 3),
            "qdrant_upsert_seconds": round(upsert_seconds, 3),
            "indexing_and_count_seconds": round(indexing_seconds, 3),
            "setup_plus_index_and_count_seconds": round(total_seconds, 3),
            "chunks_per_second": round(len(kb.chunks) / indexing_seconds, 2),
            "chunks_per_second_including_setup": round(len(kb.chunks) / total_seconds, 2),
            "embedding_device": identity.get("device"),
            "embedding_requests": (len(kb.chunks) + 7) // 8,
            "max_batch_size": peak_batch_size,
            "verified_points": verified_count,
            "process_rss_after_candidate_mib": round(rss_after_candidate_mib, 1) if rss_after_candidate_mib is not None else None,
            "process_peak_rss_sampled_mib": round(peak_rss_mib, 1) if peak_rss_mib is not None else None,
            "gpu_used_mib_before": baseline_gpu,
            "gpu_used_mib_after": gpu_memory_mib(),
            "temporary_collection_only": True,
            "temporary_collection_deleted": True,
            "published_or_activated": False,
        }
    finally:
        async with httpx.AsyncClient(timeout=30, headers=retriever.headers) as client:
            response = await client.delete(
                f"{retriever.url}/collections/{retriever.collection}"
            )
            if response.status_code not in (200, 404):
                response.raise_for_status()
            check = await client.get(f"{retriever.url}/collections/{retriever.collection}")
            if check.status_code != 404:
                raise RuntimeError("Temporary benchmark collection was not removed.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="Reviewed document candidate version in PostgreSQL")
    args = parser.parse_args()
    try:
        result = asyncio.run(benchmark(args.version))
    except ModuleNotFoundError as exc:
        print(json.dumps({"passed": False, "error_type": type(exc).__name__, "missing_module": exc.name}))
        return 1
    except Exception as exc:
        print(json.dumps({"passed": False, "error_type": type(exc).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
