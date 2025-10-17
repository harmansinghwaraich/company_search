import pytest
import asyncio
from types import SimpleNamespace

from app.services.search_service import CompanySearchService
from app.models.schemas import SearchRequest


class DummyES:
    def __init__(self):
        self._tags_docs = [
            {
                "_id": "john_favorites_1",
                "_source": {
                    "username": "john",
                    "email": "john@example.com",
                    "tag_name": "favorites",
                    "company_id": "1",
                    "tagged_at": "2024-01-01T00:00:00Z",
                },
            },
            {
                "_id": "john_favorites_2",
                "_source": {
                    "username": "john",
                    "email": "john@example.com",
                    "tag_name": "favorites",
                    "company_id": "2",
                    "tagged_at": "2024-01-02T00:00:00Z",
                },
            },
        ]

    async def search(self, **kwargs):
        index = kwargs.get("index")
        size = kwargs.get("size")
        aggs = kwargs.get("aggs")
        query = kwargs.get("query")

        # Aggregations for get_user_tags
        if size == 0 and aggs and "unique_tags" in aggs:
            return {
                "aggregations": {
                    "unique_tags": {"buckets": [{"key": "favorites", "doc_count": 2}]}
                }
            }

        # company details lookup for get_tagged_companies
        if index in ("company_intelligent", "company_vector") and query and "ids" in query:
            values = query["ids"]["values"]
            hits = []
            for cid in values:
                hits.append({"_id": cid, "_source": {"name": f"Company {cid}"}})
            return {
                "hits": {
                    "total": {"value": len(hits), "relation": "eq"},
                    "hits": hits,
                },
                "took": 3,
            }

        # tags search for get_tagged_companies
        if index in ("company_tags_intelligent", "company_tags_vector"):
            return {
                "hits": {
                    "total": {"value": len(self._tags_docs), "relation": "eq"},
                    "hits": self._tags_docs,
                },
                "took": 4,
            }

        # Default search (used by intelligent_search/vector_search)
        return {
            "hits": {
                "total": {"value": 1, "relation": "eq"},
                "hits": [
                    {"_id": "1", "_score": 1.23, "_source": {"name": "ACME"}},
                ],
            },
            "took": 5,
        }


@pytest.mark.asyncio
async def test_intelligent_search_basic():
    service = CompanySearchService(DummyES())
    req = SearchRequest(query="acme", page=1, size=10)
    res = await service.intelligent_search(req)
    assert res.total == 1
    assert res.hits[0].source["name"] == "ACME"


@pytest.mark.asyncio
async def test_vector_search_fallback_to_intelligent_on_no_query():
    service = CompanySearchService(DummyES())
    req = SearchRequest(query=None, page=1, size=10)
    res = await service.vector_search(req)
    assert res.total == 1


@pytest.mark.asyncio
async def test_get_tagged_companies_combines_tag_and_company_info():
    es = DummyES()
    service = CompanySearchService(es)
    res = await service.get_tagged_companies(
        search_type="synonym", username="john", page=1, size=10, tag_name="favorites"
    )
    assert res["success"] is True
    assert res["total"] == 2
    assert all("company_info" in t for t in res["tags"])  # joined


@pytest.mark.asyncio
async def test_get_user_tags_returns_aggregation():
    es = DummyES()
    service = CompanySearchService(es)
    res = await service.get_user_tags(search_type="synonym", username="john")
    assert res["success"] is True
    assert res["username"] == "john"
    assert res["tags"][0]["tag_name"] == "favorites"









