from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.errors import install_error_handlers
from app.api.routes import meta, sources, subscriptions, vacancies
from app.core.config import get_settings
from app.core.http import configure_shared_cache
from app.core.logging import configure_logging
from app.db.session import dispose_engine
from app.jobs.queue import close_queue


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    configure_shared_cache(settings.redis_url)
    yield
    await close_queue()
    await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    # В продакшене документацию API не публикуем — она для разработки
    docs = settings.env != "prod"
    app = FastAPI(
        title="Vacancy Hub API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
    install_error_handlers(app)
    app.include_router(vacancies.router)
    app.include_router(meta.router)
    app.include_router(sources.router)
    app.include_router(subscriptions.router)
    return app


app = create_app()
