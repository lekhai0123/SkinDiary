"""Bound raw request bodies before endpoint parsing or temporary-file spooling."""
from __future__ import annotations


class _UploadBodyTooLarge(BaseException):
    """Internal control flow used after the middleware has sent a 413."""


class RequestBodyLimitMiddleware:
    """Limit selected route bodies, including chunked requests.

    The PDF endpoint separately enforces its 30 MiB file-payload limit. This
    outer limit bounds multipart overhead and protects the form parser's spool.
    """

    def __init__(self, app, max_body_bytes: int = 32 * 1024 * 1024, limits_by_path: dict[str, int] | None = None):
        if max_body_bytes <= 0:
            raise ValueError("max_body_bytes must be positive")
        self.app = app
        self.max_body_bytes = max_body_bytes
        self.limits_by_path = dict(limits_by_path or {})
        if any(limit <= 0 for limit in self.limits_by_path.values()):
            raise ValueError("route body limits must be positive")

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("method") != "POST":
            await self.app(scope, receive, send)
            return
        if scope.get("path") not in {"/api/admin/jobs", "/api/chat"}:
            await self.app(scope, receive, send)
            return
        limit = self.limits_by_path.get(scope["path"], self.max_body_bytes)
        headers = {key.lower(): value for key, value in scope.get("headers", [])}

        async def reject():
            body = ('{"detail":"Kích thước yêu cầu vượt giới hạn.",'
                    '"error":{"code":"payload_too_large","message":"Kích thước yêu cầu vượt giới hạn."}}').encode("utf-8")
            await send({
                "type": "http.response.start",
                "status": 413,
                "headers": [(b"content-type", b"application/json; charset=utf-8"), (b"content-length", str(len(body)).encode("ascii"))],
            })
            await send({"type": "http.response.body", "body": body})

        raw_length = headers.get(b"content-length")
        if raw_length is not None:
            try:
                if int(raw_length) > limit:
                    await reject()
                    return
            except ValueError:
                await send({
                    "type": "http.response.start",
                    "status": 400,
                    "headers": [(b"content-type", b"application/json; charset=utf-8")],
                })
                body = ('{"detail":"Content-Length không hợp lệ.",'
                        '"error":{"code":"invalid_request","message":"Content-Length không hợp lệ."}}').encode("utf-8")
                await send({"type": "http.response.body", "body": body, "more_body": False})
                return

        consumed = 0

        async def limited_receive():
            nonlocal consumed
            message = await receive()
            if message.get("type") == "http.request":
                consumed += len(message.get("body", b""))
                if consumed > limit:
                    await reject()
                    raise _UploadBodyTooLarge()
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _UploadBodyTooLarge:
            return
