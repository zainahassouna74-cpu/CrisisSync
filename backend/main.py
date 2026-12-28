"""CrisisSync API and website. Start with: uvicorn backend.main:app"""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import InterfaceError, OperationalError, ProgrammingError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from .config import PRODUCTION, check_settings
from .database import engine
from .middleware import SecurityMiddleware
from .routers import account, admin, incidents, public, register, reports
from .services.classifier import load_model

log = logging.getLogger("crisissync")
WEB = Path(__file__).resolve().parent.parent / "web"


@asynccontextmanager
async def lifespan(_app):
    check_settings()
    load_model()            # stop now, not on the first report, if the model file is missing
    yield
    engine.dispose()


app = FastAPI(title="CrisisSync API", version="2.0.0", lifespan=lifespan, redoc_url=None,
              docs_url=None if PRODUCTION else "/docs", openapi_url=None if PRODUCTION else "/openapi.json")
app.add_middleware(GZipMiddleware, minimum_size=1000)      # smaller downloads on weak connections
app.add_middleware(SecurityMiddleware)
for router in (public, register, account, reports, incidents, admin):
    app.include_router(router.router)


@app.exception_handler(OperationalError)
@app.exception_handler(InterfaceError)
@app.exception_handler(PoolTimeout)
async def database_down(_request: Request, error: Exception):
    log.error("Database unavailable: %s", type(error).__name__)     # never log the connection details
    return JSONResponse({"detail": "قاعدة البيانات غير متاحة مؤقتًا. حاول بعد قليل."}, 503)


@app.get("/api/health", tags=["system"])
def health() -> dict:
    """The process is running. Does not touch the database."""
    return {"status": "ok"}


@app.get("/api/ready", tags=["system"])
def ready() -> dict:
    """The process can answer real requests: database reachable and tables created."""
    try:
        with engine.connect() as connection:
            version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except ProgrammingError:
        raise HTTPException(503, "جداول قاعدة البيانات غير جاهزة. شغّل: alembic upgrade head")
    return {"status": "ready", "database_version": version}


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
def unknown_endpoint(path: str):
    raise HTTPException(404, "المسار غير موجود.")


class Website(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"      # always check for a newer version (cheap 304 answers)
        return response


app.mount("/", Website(directory=WEB, html=True), name="web")
