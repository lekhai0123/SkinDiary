"""Temporary GPU reservation for large, authenticated local indexing jobs."""
from __future__ import annotations

from contextlib import asynccontextmanager
import ipaddress
import os
from pathlib import Path
import shutil
import subprocess
import json
from urllib.parse import urlsplit
import asyncio

import httpx

ROOT = Path(__file__).resolve().parent
TOKEN_PATH = ROOT / "infra" / "runtime" / "model-control-token"
EMBEDDING_MODEL = "BAAI/bge-m3"
EMBEDDING_REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
RERANKER_MODEL = "BAAI/bge-reranker-v2-m3"
RERANKER_REVISION = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"


class ModelDeviceSessionError(RuntimeError):
    pass


def _local_url(value: str) -> bool:
    try:
        host = urlsplit(value).hostname
        return bool(host and (host.lower() == "localhost" or ipaddress.ip_address(host).is_loopback))
    except ValueError:
        return False


def _token(path: Path) -> str:
    try:
        token = path.read_text(encoding="ascii").strip()
    except OSError:
        raise ModelDeviceSessionError("model_control_not_configured") from None
    if len(token) != 64 or any(c not in "0123456789abcdef" for c in token):
        raise ModelDeviceSessionError("model_control_not_configured")
    return token


@asynccontextmanager
async def gpu_embedding_session(*, client_factory=None, token_path: Path = TOKEN_PATH):
    """Move reranker CUDA→CPU, reserve CUDA for embeddings, then restore.

    Both services serialize this operation with inference. URLs must be
    loopback before the control token is sent. If setup fails, prior device
    placement is restored before the caller continues or persists any result.
    """
    embedding_url = os.environ.get("EMBEDDING_URL", "http://127.0.0.1:8766/v1").rstrip("/").removesuffix("/v1")
    reranker_url = os.environ.get("RERANKER_URL", "http://127.0.0.1:8768").rstrip("/")
    if not _local_url(embedding_url) or not _local_url(reranker_url):
        raise ModelDeviceSessionError("model_control_requires_loopback")
    token = _token(Path(token_path))
    factory = client_factory or httpx.AsyncClient
    async with factory(timeout=45) as client:
        try:
            emb_response = await client.get(embedding_url + "/health")
            emb_response.raise_for_status()
            rank_response = await client.get(reranker_url + "/health")
            rank_response.raise_for_status()
            embedding = emb_response.json()
            reranker = rank_response.json()
        except (httpx.HTTPError, ValueError):
            raise ModelDeviceSessionError("model_services_unavailable") from None
        if not isinstance(embedding, dict) or not isinstance(reranker, dict):
            raise ModelDeviceSessionError("model_identity_mismatch")
        if (embedding.get("model"), embedding.get("revision"), embedding.get("dimension")) != (
            EMBEDDING_MODEL, EMBEDDING_REVISION, 1024
        ) or (reranker.get("model"), reranker.get("revision"), reranker.get("max_tokens"), reranker.get("normalization")) != (
            RERANKER_MODEL, RERANKER_REVISION, 2048, "sigmoid_logit"
        ):
            raise ModelDeviceSessionError("model_identity_mismatch")
        if not embedding.get("device_control_enabled") or not reranker.get("device_control_enabled"):
            raise ModelDeviceSessionError("model_control_not_enabled")
        original = {"embedding": embedding.get("device"), "reranker": reranker.get("device")}
        if any(value not in ("cpu", "cuda") for value in original.values()):
            raise ModelDeviceSessionError("model_device_unknown")
        current = dict(original)
        headers = {"X-Model-Control-Token": token}

        async def set_device(name: str, base: str, target: str):
            response = await client.post(base + "/control/device", json={"device": target}, headers=headers)
            response.raise_for_status()
            body = response.json()
            if body.get("device") != target:
                raise ModelDeviceSessionError("model_device_change_unconfirmed")
            current[name] = target

        switched = []

        async def restore_original():
            # Always issue idempotent restore requests. A timed-out/cancelled
            # POST may have changed the server model even if this client never
            # received its response, so local `current` is not authoritative.
            try:
                await set_device("embedding", embedding_url, original["embedding"])
                await set_device("reranker", reranker_url, original["reranker"])
            except asyncio.CancelledError:
                raise
            except BaseException:
                raise ModelDeviceSessionError("model_device_restore_failed") from None

        try:
            if current["reranker"] == "cuda":
                await set_device("reranker", reranker_url, "cpu")
                switched.append("reranker")
            if current["embedding"] == "cpu":
                await set_device("embedding", embedding_url, "cuda")
                switched.append("embedding")
            yield {"initial": original, "active": dict(current), "switched": list(switched)}
        except BaseException as exc:
            # This also runs for task cancellation. Restore in safe order:
            # embedding first, then the original reranker placement.
            await restore_original()
            if isinstance(exc, asyncio.CancelledError):
                raise
            if isinstance(exc, ModelDeviceSessionError):
                raise
            if isinstance(exc, Exception):
                raise ModelDeviceSessionError("model_device_session_failed") from None
            raise
        else:
            await restore_original()


def _lms_call(*args):
    executable = shutil.which("lms")
    if not executable:
        raise ModelDeviceSessionError("lm_studio_cli_unavailable")
    result = subprocess.run([executable, *args], capture_output=True, text=True, timeout=300)
    if result.returncode:
        raise ModelDeviceSessionError("lm_studio_model_control_failed")
    return result.stdout


def _loaded_lm_studio_model(identifier):
    try:
        models = json.loads(_lms_call("ps", "--json"))
    except (ValueError, subprocess.SubprocessError):
        raise ModelDeviceSessionError("lm_studio_state_unavailable") from None
    if not isinstance(models, list):
        raise ModelDeviceSessionError("lm_studio_state_unavailable")
    return next((m for m in models if isinstance(m, dict) and m.get("type") == "llm"
                 and m.get("identifier") == identifier), None)


@asynccontextmanager
async def gpu_embedding_session_with_lm_studio(**kwargs):
    """Reserve GPU for bulk embedding while preserving the configured local LLM.

    LM Studio's loaded generation model can leave too little VRAM for BGE-M3.
    When that exact configured model is loaded, unload it before switching
    embedding/reranker devices, then restore its model, context and parallelism.
    """
    identifier = os.environ.get("LM_STUDIO_MODEL", "gemma-4-e2b-it")
    model = await asyncio.to_thread(_loaded_lm_studio_model, identifier)
    if model is None:
        async with gpu_embedding_session(**kwargs):
            yield
        return
    model_key = model.get("modelKey")
    if not isinstance(model_key, str) or not model_key:
        raise ModelDeviceSessionError("lm_studio_model_identity_missing")
    await asyncio.to_thread(_lms_call, "unload", identifier)
    try:
        if await asyncio.to_thread(_loaded_lm_studio_model, identifier) is not None:
            raise ModelDeviceSessionError("lm_studio_unload_unconfirmed")
        async with gpu_embedding_session(**kwargs):
            yield
    finally:
        args = ["load", model_key, "--gpu", "max", "--yes"]
        context = model.get("contextLength")
        parallel = model.get("parallel")
        if isinstance(context, int) and context > 0:
            args += ["--context-length", str(context)]
        if isinstance(parallel, int) and parallel > 0:
            args += ["--parallel", str(parallel)]
        if isinstance(model.get("identifier"), str):
            args += ["--identifier", model["identifier"]]
        await asyncio.to_thread(_lms_call, *args)
        restored = await asyncio.to_thread(_loaded_lm_studio_model, identifier)
        if restored is None:
            raise ModelDeviceSessionError("lm_studio_restore_failed")
