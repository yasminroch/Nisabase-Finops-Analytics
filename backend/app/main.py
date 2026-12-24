import os
from contextlib import asynccontextmanager

from anyio import to_thread
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .routers import ai, auth, dashboard, data_upload, queries
from .security import SecurityMiddleware, hash_password
from .services import database
from .services.duckdb_service import close_db_service, get_db_service

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    to_thread.current_default_thread_limiter().total_tokens = settings.worker_threads
    database.init_db()
    database.upsert_admin(settings.admin_email, hash_password(settings.admin_password))
    get_db_service()
    yield
    close_db_service()


# Documentação interativa desligada: ela descreveria toda a API a quem não fez login.
app = FastAPI(
    title="Nisabase",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
app.add_middleware(SecurityMiddleware, max_body_bytes=settings.max_body_bytes)

for module in (auth, queries, ai, dashboard, data_upload):
    app.include_router(module.router)


@app.exception_handler(RequestValidationError)
async def invalid_request(_, exc: RequestValidationError):
    """Informa só os campos com problema. O padrão do FastAPI devolveria o que foi digitado."""
    fields = {str(error["loc"][-1]) for error in exc.errors() if len(error["loc"]) > 1}
    detail = "Dados inválidos" + (f": {', '.join(sorted(fields))}" if fields else "")
    return JSONResponse(status_code=422, content={"detail": detail})


@app.get("/health")
async def health():
    return {"status": "healthy"}


# O frontend é servido pela mesma origem, o que dispensa CORS.
if os.path.isdir(settings.static_path):
    app.mount("/", StaticFiles(directory=settings.static_path, html=True), name="frontend")
