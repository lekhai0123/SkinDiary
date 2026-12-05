"""Regression tests for bounding raw admin PDF upload bodies."""
import asyncio
import json

from request_limits import RequestBodyLimitMiddleware


def scope(headers, *, path="/api/admin/jobs", method="POST"):
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 10000),
        "server": ("127.0.0.1", 8767),
    }


def test_content_length_rejected_before_downstream_or_body_read():
    async def run():
        called = False

        async def app(_scope, _receive, _send):
            nonlocal called
            called = True

        async def receive():
            raise AssertionError("body should not be read when Content-Length is already over limit")

        sent = []

        async def send(message):
            sent.append(message)

        middleware = RequestBodyLimitMiddleware(app, max_body_bytes=10)
        await middleware(scope([(b"content-type", b"multipart/form-data; boundary=x"), (b"content-length", b"11")]), receive, send)
        assert not called
        assert sent[0]["status"] == 413
        assert int(dict(sent[0]["headers"])[b"content-length"]) == len(sent[1]["body"])
        body=json.loads(sent[1]["body"])
        assert "vượt giới hạn" in body["detail"]
        assert body["error"]["code"]=="payload_too_large"

    asyncio.run(run())


def test_streamed_upload_without_content_length_is_bounded():
    async def run():
        chunks = [b"123456", b"78901"]
        calls = 0
        downstream_called = False
        sent = []

        async def receive():
            nonlocal calls
            calls += 1
            if chunks:
                return {"type": "http.request", "body": chunks.pop(0), "more_body": bool(chunks)}
            return {"type": "http.request", "body": b"", "more_body": False}

        async def app(_scope, limited_receive, _send):
            nonlocal downstream_called
            downstream_called = True
            while True:
                message = await limited_receive()
                if not message.get("more_body"):
                    break

        async def send(message):
            sent.append(message)

        middleware = RequestBodyLimitMiddleware(app, max_body_bytes=10)
        await middleware(scope([(b"content-type", b"multipart/form-data; boundary=x")]), receive, send)
        assert downstream_called
        assert calls == 2
        assert sent[0]["status"] == 413
        assert len(sent) == 2

    asyncio.run(run())


def test_limit_is_scoped_to_admin_multipart_upload_only():
    async def run():
        called = False

        async def app(_scope, _receive, send):
            nonlocal called
            called = True
            await send({"type": "http.response.start", "status": 204, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        async def receive():
            raise AssertionError("non-upload request should pass through untouched")

        sent = []

        async def send(message):
            sent.append(message)

        middleware = RequestBodyLimitMiddleware(app, max_body_bytes=1)
        await middleware(scope([(b"content-type", b"application/json"), (b"content-length", b"999")], path="/api/admin/jobs/123"), receive, send)
        assert called
        assert sent[0]["status"] == 204

    asyncio.run(run())


def test_chat_has_smaller_route_specific_json_limit():
    async def run():
        called = False
        sent = []

        async def app(_scope, _receive, _send):
            nonlocal called
            called = True

        async def receive():
            raise AssertionError("oversized chat request must be rejected from Content-Length")

        async def send(message):
            sent.append(message)

        middleware = RequestBodyLimitMiddleware(app, max_body_bytes=32, limits_by_path={"/api/chat":8})
        await middleware(scope([(b"content-type", b"application/json"), (b"content-length", b"9")], path="/api/chat"), receive, send)
        assert not called
        assert sent[0]["status"] == 413
        assert json.loads(sent[1]["body"])["error"]["code"]=="payload_too_large"

    asyncio.run(run())
