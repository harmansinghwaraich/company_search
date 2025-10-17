from fastapi import APIRouter
from .routes import search

api_router = APIRouter()
api_router.include_router(search.router, prefix="/v1", tags=["search"])









