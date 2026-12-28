"""Security headers, request size limit and rate limits.

Written as one plain ASGI class instead of the two stacked middlewares of the previous version.
"""
import time
from collections import OrderedDict

from starlette.responses import JSONResponse

from .config import PRODUCTION, TRUST_PROXY_HEADERS

MAX_BODY = 16 * 1024
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; "
       "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
HEADERS = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
           "Permissions-Policy": "camera=(), microphone=(), geolocation=()"}
# (method, path start): requests allowed per minute from one address
LIMITS = {("POST", "/api/auth/login"): 10, ("POST", "/api/reports"): 20, ("GET", "/api/track/"): 30,
          ("POST", "/api/institutions/register"): 5}


class RateLimiter:
    """Counts requests per key in the last minute. Memory is per server process."""
    def __init__(self):
        self.hits: OrderedDict[tuple, list[float]] = OrderedDict()

    def allow(self, key: tuple, limit: int, seconds: int = 60) -> bool:
        now = time.monotonic()
        recent = [t for t in self.hits.pop(key, []) if now - t < seconds]
        allowed = len(recent) < limit
        self.hits[key] = recent + [now] if allowed else recent
        while len(self.hits) > 10_000:
            self.hits.popitem(last=False)
        return allowed


limiter = RateLimiter()


def client_address(scope, headers) -> str:
    if TRUST_PROXY_HEADERS and headers.get(b"x-forwarded-for"):
        return headers[b"x-forwarded-for"].decode("latin-1").split(",")[0].strip()
    return scope["client"][0] if scope.get("client") else "unknown"


def rate_rule(method: str, path: str) -> tuple[str, int]:
    for (rule_method, start), limit in LIMITS.items():
        exact = start.endswith("/") or path.rstrip("/") == start
        if method == rule_method and path.startswith(start) and exact:
            return start, limit
    return ("read", 240) if method == "GET" else ("write", 60)


class SecurityMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path, headers = scope["path"], dict(scope["headers"])
        is_api = path.startswith("/api/")

        async def secure_send(message):
            if message["type"] == "http.response.start":
                extra = dict(HEADERS)
                if not path.startswith(("/docs", "/openapi")):      # the local API docs page loads outside scripts
                    extra["Content-Security-Policy"] = CSP
                if PRODUCTION:
                    extra["Strict-Transport-Security"] = "max-age=31536000"
                if is_api:
                    extra["Cache-Control"] = "no-store"
                message["headers"] = list(message.get("headers", [])) + [(k.lower().encode(), v.encode()) for k, v in extra.items()]
            await send(message)

        async def refuse(status, detail, **more):
            await JSONResponse({"detail": detail}, status, **more)(scope, receive, secure_send)

        if is_api and path not in ("/api/health", "/api/ready"):
            name, limit = rate_rule(scope["method"], path)
            if not limiter.allow((client_address(scope, headers), name), limit):
                return await refuse(429, "طلبات كثيرة. انتظر دقيقة ثم حاول مجددًا.", headers={"Retry-After": "60"})
        length = headers.get(b"content-length", b"0")
        if not length.isdigit() or int(length) > MAX_BODY:
            return await refuse(413, "حجم الطلب أكبر من المسموح.")
        if b"transfer-encoding" not in headers:
            return await self.app(scope, receive, secure_send)

        # Size not announced: read the body here, stop at the limit, then hand it to the app.
        body, more = b"", True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body, more = body + message.get("body", b""), message.get("more_body", False)
            if len(body) > MAX_BODY:
                return await refuse(413, "حجم الطلب أكبر من المسموح.")
        waiting = [{"type": "http.request", "body": body, "more_body": False}]

        async def replay():
            return waiting.pop() if waiting else await receive()
        await self.app(scope, replay, secure_send)
