from typing import Optional, Tuple

from elasticsearch import AsyncElasticsearch

from .config import settings
from .logging_config import get_logger


_es_client: Optional[AsyncElasticsearch] = None
_logger = get_logger("deps.es")


def _build_basic_auth() -> Optional[Tuple[str, str]]:
    username = settings.es_username
    password = settings.es_password

    # If a password is set but username is missing, assume default "elastic"
    if (password and not username):
        username = "elastic"

    if username and password:
        return (username, password)
    return None


async def init_es_client() -> None:
    global _es_client
    if _es_client is not None:
        return

    basic_auth = _build_basic_auth()

    _logger.info("es_client_initializing", host=settings.es_host)
    _es_client = AsyncElasticsearch(
        settings.es_host,
        verify_certs=settings.es_verify_ssl,
        basic_auth=basic_auth,
        request_timeout=settings.es_request_timeout_sec,
        connections_per_node=settings.es_max_connections,
    )
    _logger.info("es_client_initialized")


async def close_es_client() -> None:
    global _es_client
    if _es_client is not None:
        _logger.info("es_client_closing")
        await _es_client.close()
        _es_client = None
        _logger.info("es_client_closed")


def get_es_client() -> AsyncElasticsearch:
    if _es_client is None:
        raise RuntimeError("Elasticsearch client is not initialized. Call init_es_client() on startup.")
    return _es_client


