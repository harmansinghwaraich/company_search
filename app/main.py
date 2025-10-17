from fastapi import FastAPI
from fastapi.responses import ORJSONResponse
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .logging_config import configure_logging, get_logger
from .deps import init_es_client, close_es_client
from .api.router import api_router
from .middleware.logging_middleware import RequestLoggingMiddleware

configure_logging(settings.log_level)
logger = get_logger("app")

app = FastAPI(title="Company Search API", default_response_class=ORJSONResponse)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestLoggingMiddleware)


@app.on_event("startup")
async def on_startup():
    await init_es_client()
    logger.info("startup_complete", app_env=settings.app_env)


@app.on_event("shutdown")
async def on_shutdown():
    await close_es_client()
    logger.info("shutdown_complete")


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


app.include_router(api_router, prefix="/api")
