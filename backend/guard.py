import os
import threading
import time
from collections import OrderedDict
from fastapi import Request
from starlette.responses import JSONResponse

class RateLimiter:
    """Bounded per-process sliding window. Use an ingress limit for multi-replica deployments."""
    def __init__(self):
        self.entries = OrderedDict()
        self.lock = threading.Lock()

    def allow(self, key, limit, seconds=60):
        now = time.monotonic()
        with self.lock:
            hits = self.entries.pop(key, [])
            hits = [t for t in hits if now - t < seconds]
            allowed = len(hits) < limit
            if allowed:
                hits.append(now)
            self.entries[key] = hits
            while len(self.entries) > 10000:
                self.entries.popitem(last=False)
            return allowed

limiter = RateLimiter()

_CSP = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"

def is_production():
    return os.getenv("APP_ENV", "").strip().lower() == "production"

def _client_ip(request: Request) -> str:
    if os.getenv("TRUST_PROXY_HEADERS", "").strip() == "1":
        forwarded = request.headers.get("x-forwarded-for", "").strip()
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"

def _rate_bucket(path: str, method: str) -> tuple[str, int]:
    norm = path.rstrip("/") or "/"
    if norm == "/api/login" and method == "POST":
        return "login", 10
    if norm == "/api/incidents" and method == "POST":
        return "report", 30
    if norm.startswith("/api/track/"):
        return "track", 30
    if method in {"POST", "PUT", "PATCH", "DELETE"}:
        return "write", 60
    return "read", 120

def apply_security_headers(response, path: str = ""):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    # API docs use external scripts in development only.
    if is_production():
        response.headers["Content-Security-Policy"] = _CSP
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    elif not path.startswith("/docs") and not path.startswith("/redoc"):
        response.headers["Content-Security-Policy"] = _CSP
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response

async def security_middleware(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/"):
        bucket, limit = _rate_bucket(path, request.method)
        if not limiter.allow((_client_ip(request), bucket), limit):
            return apply_security_headers(
                JSONResponse({"detail": "Too many requests. Try again in a minute."}, status_code=429, headers={"Retry-After": "60"}),
                path,
            )
    length = request.headers.get("content-length")
    if length:
        try:
            if int(length) > 16384:
                return apply_security_headers(JSONResponse({"detail": "Request too large"}, status_code=413), path)
        except ValueError:
            return apply_security_headers(JSONResponse({"detail": "Invalid content length"}, status_code=400), path)
    response = await call_next(request)
    return apply_security_headers(response, path)


class BodyLimitMiddleware:
    """Bound request bodies even when clients omit Content-Length."""
    def __init__(self, app, max_bytes=16384):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH"}:
            return await self.app(scope, receive, send)
        chunks = []
        size = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > self.max_bytes:
                response = apply_security_headers(
                    JSONResponse({"detail": "Request too large"}, status_code=413),
                    scope.get("path", ""),
                )
                return await response(scope, receive, send)
            chunks.append(chunk)
            if not message.get("more_body", False):
                break
        body = b"".join(chunks)
        delivered = False
        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type":"http.request", "body":body, "more_body":False}
            return await receive()
        await self.app(scope, replay, send)

