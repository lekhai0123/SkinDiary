import asyncio
import json

import httpx
import pytest

from model_device_session import (ModelDeviceSessionError, gpu_embedding_session,
                                  gpu_embedding_session_with_lm_studio)


EMBEDDING = {
    "model": "BAAI/bge-m3",
    "revision": "5617a9f61b028005a4858fdac845db406aefb181",
    "dimension": 1024,
    "device_control_enabled": True,
}
RERANKER = {
    "model": "BAAI/bge-reranker-v2-m3",
    "revision": "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e",
    "max_tokens": 2048,
    "normalization": "sigmoid_logit",
    "device_control_enabled": True,
}


def test_reserves_embedding_gpu_and_restores_original_devices(monkeypatch, tmp_path):
    monkeypatch.setenv("EMBEDDING_URL", "http://127.0.0.1:8766/v1")
    monkeypatch.setenv("RERANKER_URL", "http://localhost:8768")
    token_path = tmp_path / "token"
    token_path.write_text("a" * 64, encoding="ascii")
    state = {"embedding": "cpu", "reranker": "cuda"}
    operations = []

    def handle(request):
        if request.method == "GET":
            body = dict(EMBEDDING if request.url.port == 8766 else RERANKER)
            body["device"] = state["embedding" if request.url.port == 8766 else "reranker"]
            return httpx.Response(200, json=body)
        assert request.headers["X-Model-Control-Token"] == "a" * 64
        name = "embedding" if request.url.port == 8766 else "reranker"
        target = json.loads(request.content)["device"]
        state[name] = target
        operations.append((name, target))
        return httpx.Response(200, json={"device": target})

    def factory(**kwargs):
        return httpx.AsyncClient(transport=httpx.MockTransport(handle), **kwargs)

    async def run():
        async with gpu_embedding_session(client_factory=factory, token_path=token_path) as info:
            assert state == {"embedding": "cuda", "reranker": "cpu"}
            assert info["switched"] == ["reranker", "embedding"]

    asyncio.run(run())
    assert operations == [
        ("reranker", "cpu"), ("embedding", "cuda"),
        ("embedding", "cpu"), ("reranker", "cuda"),
    ]
    assert state == {"embedding": "cpu", "reranker": "cuda"}


def test_failed_embedding_switch_restores_reranker_before_return(monkeypatch, tmp_path):
    monkeypatch.setenv("EMBEDDING_URL", "http://127.0.0.1:8766/v1")
    monkeypatch.setenv("RERANKER_URL", "http://127.0.0.1:8768")
    token_path = tmp_path / "token"
    token_path.write_text("b" * 64, encoding="ascii")
    state = {"embedding": "cpu", "reranker": "cuda"}

    def handle(request):
        if request.method == "GET":
            body = dict(EMBEDDING if request.url.port == 8766 else RERANKER)
            body["device"] = state["embedding" if request.url.port == 8766 else "reranker"]
            return httpx.Response(200, json=body)
        name = "embedding" if request.url.port == 8766 else "reranker"
        target = json.loads(request.content)["device"]
        if name == "embedding" and target == "cuda":
            return httpx.Response(409, json={"detail": "synthetic headroom refusal"})
        state[name] = target
        return httpx.Response(200, json={"device": target})

    def factory(**kwargs):
        return httpx.AsyncClient(transport=httpx.MockTransport(handle), **kwargs)

    async def run():
        with pytest.raises(ModelDeviceSessionError, match="model_device_session_failed"):
            async with gpu_embedding_session(client_factory=factory, token_path=token_path):
                pytest.fail("session should not begin after failed device setup")

    asyncio.run(run())
    assert state == {"embedding": "cpu", "reranker": "cuda"}


def test_refuses_uncontrolled_or_untrusted_remote_services(monkeypatch, tmp_path):
    token_path = tmp_path / "token"
    token_path.write_text("c" * 64, encoding="ascii")
    monkeypatch.setenv("EMBEDDING_URL", "https://example.org/v1")
    monkeypatch.setenv("RERANKER_URL", "http://127.0.0.1:8768")

    async def run():
        with pytest.raises(ModelDeviceSessionError, match="loopback"):
            async with gpu_embedding_session(token_path=token_path):
                pass

    asyncio.run(run())


def test_missing_control_token_fails_before_contacting_services(monkeypatch, tmp_path):
    monkeypatch.setenv("EMBEDDING_URL", "http://127.0.0.1:8766/v1")
    monkeypatch.setenv("RERANKER_URL", "http://127.0.0.1:8768")

    async def run():
        with pytest.raises(ModelDeviceSessionError, match="not_configured"):
            async with gpu_embedding_session(token_path=tmp_path / "missing"):
                pass

    asyncio.run(run())


def test_cancellation_restores_devices_before_propagating(monkeypatch, tmp_path):
    monkeypatch.setenv("EMBEDDING_URL", "http://127.0.0.1:8766/v1")
    monkeypatch.setenv("RERANKER_URL", "http://127.0.0.1:8768")
    token_path = tmp_path / "token"
    token_path.write_text("d" * 64, encoding="ascii")
    state = {"embedding": "cpu", "reranker": "cuda"}

    def handle(request):
        name = "embedding" if request.url.port == 8766 else "reranker"
        if request.method == "GET":
            body = dict(EMBEDDING if name == "embedding" else RERANKER)
            body["device"] = state[name]
            return httpx.Response(200, json=body)
        target = json.loads(request.content)["device"]
        state[name] = target
        return httpx.Response(200, json={"device": target})

    def factory(**kwargs):
        return httpx.AsyncClient(transport=httpx.MockTransport(handle), **kwargs)

    async def run():
        with pytest.raises(asyncio.CancelledError):
            async with gpu_embedding_session(client_factory=factory, token_path=token_path):
                assert state == {"embedding": "cuda", "reranker": "cpu"}
                raise asyncio.CancelledError()

    asyncio.run(run())
    assert state == {"embedding": "cpu", "reranker": "cuda"}


def test_uncertain_control_response_still_restores_server_state(monkeypatch, tmp_path):
    monkeypatch.setenv("EMBEDDING_URL", "http://127.0.0.1:8766/v1")
    monkeypatch.setenv("RERANKER_URL", "http://127.0.0.1:8768")
    token_path = tmp_path / "token"
    token_path.write_text("e" * 64, encoding="ascii")
    state = {"embedding": "cpu", "reranker": "cuda"}
    lost_embedding_response = False

    def handle(request):
        nonlocal lost_embedding_response
        name = "embedding" if request.url.port == 8766 else "reranker"
        if request.method == "GET":
            body = dict(EMBEDDING if name == "embedding" else RERANKER)
            body["device"] = state[name]
            return httpx.Response(200, json=body)
        target = json.loads(request.content)["device"]
        state[name] = target
        if name == "embedding" and target == "cuda" and not lost_embedding_response:
            lost_embedding_response = True
            raise httpx.ReadTimeout("synthetic lost response")
        return httpx.Response(200, json={"device": target})

    def factory(**kwargs):
        return httpx.AsyncClient(transport=httpx.MockTransport(handle), **kwargs)

    async def run():
        with pytest.raises(ModelDeviceSessionError, match="model_device_session_failed"):
            async with gpu_embedding_session(client_factory=factory, token_path=token_path):
                pytest.fail("session should not begin when the switch response is lost")

    asyncio.run(run())
    assert lost_embedding_response
    assert state == {"embedding": "cpu", "reranker": "cuda"}


def test_gpu_index_session_temporarily_unloads_and_restores_configured_lm(monkeypatch):
    calls=[]
    model={"type":"llm","identifier":"gemma-4-e2b-it","modelKey":"community/gemma.gguf",
           "contextLength":4096,"parallel":1}
    state={"model":dict(model)}
    def loaded(identifier):
        calls.append(("inspect",identifier))
        return state["model"]
    def lms_call(*args):
        calls.append(("lms",*args))
        if args[0]=='unload': state['model']=None
        elif args[0]=='load': state['model']=dict(model)
        return ''
    monkeypatch.setenv('LM_STUDIO_MODEL','gemma-4-e2b-it')
    monkeypatch.setattr('model_device_session._loaded_lm_studio_model',loaded)
    monkeypatch.setattr('model_device_session._lms_call',lms_call)
    from contextlib import asynccontextmanager
    @asynccontextmanager
    async def gpu_session(**kwargs):
        calls.append(('gpu','enter'))
        yield
        calls.append(('gpu','exit'))
    monkeypatch.setattr('model_device_session.gpu_embedding_session',gpu_session)
    async def run():
        async with gpu_embedding_session_with_lm_studio():
            assert state['model'] is None
    asyncio.run(run())
    assert calls[1]==('lms','unload','gemma-4-e2b-it')
    assert calls[2]==('inspect','gemma-4-e2b-it')
    assert calls[3]==('gpu','enter') and calls[4]==('gpu','exit')
    assert calls[5][:3]==('lms','load','community/gemma.gguf')
    assert '--context-length' in calls[5] and '4096' in calls[5]
    assert '--parallel' in calls[5] and '1' in calls[5]
    assert state['model']==model
