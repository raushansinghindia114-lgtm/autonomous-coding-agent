"""Bound requests before JSON parsing. One API process serves one local operator."""
from collections import deque
from secrets import compare_digest
from time import monotonic

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

MAX_BODY = 65536


class RequestLimits:
    def __init__(self, app, *, writes_per_minute=60):
        self.app = app
        self.writes = deque()
        self.limit = writes_per_minute

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def respond(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "no-referrer"
            await send(message)

        async def reject(status, detail, headers=None):
            response = JSONResponse({"detail": detail}, status_code=status, headers=headers)
            await response(scope, receive, respond)

        if scope["path"] in ("/health", "/docs", "/docs/oauth2-redirect", "/redoc",
                             "/openapi.json"):
            return await self.app(scope, receive, respond)
        headers = Headers(scope=scope)
        keys = headers.getlist("x-api-key")
        if len(keys) != 1 or not compare_digest(keys[0].encode(), scope["app"].state.key):
            return await reject(401, "Invalid API key")
        if scope["method"] != "POST":
            return await self.app(scope, receive, respond)

        now = monotonic()
        while self.writes and self.writes[0] <= now - 60:
            self.writes.popleft()
        if len(self.writes) >= self.limit:
            return await reject(429, "Request limit reached", {"Retry-After": "60"})
        self.writes.append(now)
        raw_length = headers.get("content-length", "0")
        if len(raw_length) > 10 or not raw_length.isascii() or not raw_length.isdigit():
            return await reject(400, "Invalid content length")
        if int(raw_length) > MAX_BODY:
            return await reject(413, "Request too large")

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > MAX_BODY:
                return await reject(413, "Request too large")
            body.extend(chunk)
            if not message.get("more_body"):
                break
        content_type = headers.get("content-type", "").split(";")[0].strip().lower()
        if body and (content_type != "application/json" or "content-encoding" in headers):
            return await reject(415, "Only uncompressed JSON is supported")

        async def replay():
            nonlocal body
            if body is None:
                return await receive()
            data, body = bytes(body), None
            return {"type": "http.request", "body": data, "more_body": False}

        await self.app(scope, replay, respond)
