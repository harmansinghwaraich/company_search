from typing import Optional, List, Literal
from fastapi import APIRouter, Depends, Query, HTTPException

from app.models.schemas import (
    SearchRequest,
    SearchResponse,
    TagCompanyRequest,
    UntagCompanyRequest,
    GetTaggedCompaniesResponse,
)
from app.deps import get_es_client
from app.services.search_service import CompanySearchService

router = APIRouter()


# ==================== INTELLIGENT SEARCH ENDPOINTS USING CUSTOM MAPPING WITH SYNONYMS ====================

@router.get("/search/intelligent", response_model=SearchResponse)
async def search_companies_intelligent(
    q: Optional[str] = Query(
        default=None, 
        description="Natural language query (e.g., 'tech companies in california', 'IBM', 'software firms')"
    ),
    industries: Optional[List[str]] = Query(default=None),
    cities: Optional[List[str]] = Query(default=None),
    states: Optional[List[str]] = Query(default=None),
    countries: Optional[List[str]] = Query(default=None),
    founding_year_from: Optional[int] = Query(default=None),
    founding_year_to: Optional[int] = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1),
    sort_by: Optional[str] = Query(default=None),
    sort_order: str = Query(default="desc", pattern="^(asc|desc)$"),
    shared_tags: Optional[List[str]] = Query(default=None),
    es=Depends(get_es_client),
) -> SearchResponse:
    """
    Intelligent search with natural language understanding
    
    Features:
    - Semantic matching: "software" finds "information technology" companies
    - Fuzzy matching: "I.B.M." finds "IBM"
    - Natural language: Automatically extracts location and industry from queries
    
    Examples:
    - q=IBM
    - q=tech companies in california
    - q=software firms
    - q=consulting companies in dublin
    """
    service = CompanySearchService(es)
    req = SearchRequest(
        query=q,
        industries=industries,
        cities=cities,
        states=states,
        countries=countries,
        founding_year_from=founding_year_from,
        founding_year_to=founding_year_to,
        page=page,
        size=size,
        sort_by=sort_by,
        sort_order=sort_order,
        shared_tags=shared_tags,
    )
    return await service.intelligent_search(req)


# ==================== VECTOR SEARCH ENDPOINTS USING VECTOR EMBEDDED DATA AND QUERY ====================
@router.get("/search/semantic", response_model=SearchResponse)
async def search_companies_semantic(
    q: Optional[str] = Query(default=None, description="Semantic search query"),
    industries: Optional[List[str]] = Query(default=None),
    cities: Optional[List[str]] = Query(default=None),
    states: Optional[List[str]] = Query(default=None),
    countries: Optional[List[str]] = Query(default=None),
    founding_year_from: Optional[int] = Query(default=None),
    founding_year_to: Optional[int] = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
    sort_by: Optional[str] = Query(default=None),
    sort_order: str = Query(default="desc", pattern="^(asc|desc)$"),
    shared_tags: Optional[List[str]] = Query(default=None),
    es=Depends(get_es_client),
) -> SearchResponse:
    """
    AI-powered semantic search using OpenAI embeddings
    
    Understands meaning beyond keywords
    Example: "innovative tech startups" finds creative technology companies
    """
    service = CompanySearchService(es)
    req = SearchRequest(
        query=q,
        industries=industries,
        cities=cities,
        states=states,
        countries=countries,
        founding_year_from=founding_year_from,
        founding_year_to=founding_year_to,
        page=page,
        size=size,
        sort_by=sort_by,
        sort_order=sort_order,
        shared_tags=shared_tags,
    )
    return await service.vector_search(req)

# ==================== SINGLE FILTER ENDPOINT ====================

@router.get("/search/get_filter_values")
async def get_filter_values(
    search_type: Literal["synonym", "vector"] = Query(
        ...,
        description="Type of search: 'synonym' for intelligent index, 'vector' for semantic index"
    ),
    industries: Optional[List[str]] = Query(default=None),
    cities: Optional[List[str]] = Query(default=None),
    states: Optional[List[str]] = Query(default=None),
    countries: Optional[List[str]] = Query(default=None),
    founding_year_from: Optional[int] = Query(default=None),
    founding_year_to: Optional[int] = Query(default=None),
    shared_tags: Optional[List[str]] = Query(default=None),
    es=Depends(get_es_client),
):
    """
    Get available filter values based on search type
    
    Parameters:
    - search_type: Required - "synonym" (intelligent index) or "vector" (semantic index)
    
    Returns aggregated counts for:
    - Industries (top 150)
    - Cities (top 200)      //can add pagination or dynamic search suggestions
    - States (top 200)
    - Countries (all 236)             
    - Founding years (all 234)
    - Company size ranges (all 8)
    """

    service = CompanySearchService(es)
    
    req = SearchRequest(
        industries=industries,
        cities=cities,
        states=states,
        countries=countries,
        founding_year_from=founding_year_from,
        founding_year_to=founding_year_to,
        shared_tags=shared_tags,
        page=1,
        size=0  # We only want aggregations, not results
    )
    
    try:
        filters = await service.get_filter_values(req, search_type=search_type)
        
        # Determine which index was used
        index_used = service._intelligent_index if search_type == "synonym" else service._vector_index
        
        return {
            "success": True,
            "search_type": search_type,
            "index_used": index_used,
            "filters": filters
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching filter values: {str(e)}")


# ==================== COMPANY TAGGING ENDPOINTS ====================
# API's for custom tagging
@router.post("/search/tag_company")
async def tag_company(request: TagCompanyRequest, es=Depends(get_es_client)):
    """
    Tag a company for a user
    """
    service = CompanySearchService(es)

    try:
        result = await service.tag_company(
            search_type=request.search_type,
            username=request.username,
            email=request.email,
            tag_name=request.tag_name,
            company_id=request.company_id,
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error tagging company: {str(e)}")


@router.delete("/search/untag_company")
async def untag_company(request: UntagCompanyRequest, es=Depends(get_es_client)):
    """
    Remove a tag from a company
    """
    service = CompanySearchService(es)

    try:
        result = await service.untag_company(
            search_type=request.search_type,
            username=request.username,
            tag_name=request.tag_name,
            company_id=request.company_id,
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Error untagging company: {str(e)}")


@router.get("/search/get_tagged_companies", response_model=GetTaggedCompaniesResponse)
async def get_tagged_companies(
    search_type: Literal["synonym", "vector"] = Query(
        ...,
        description="Type of search: 'synonym' for intelligent index, 'vector' for semantic index",
    ),
    username: str = Query(default=None, description="Filter by username"),
    page: int = Query(default=1, ge=1),
    tag_name: Optional[str] = Query(default=None, description="Filter by tag name"),
    size: int = Query(default=20, ge=1),
    es=Depends(get_es_client),
):
    """
    Get all tagged companies with their full information
    
    Fetches tags from company_tags index, then retrieves full company details
    from the specified company index
    
   - GET /search/get_tagged_companies?username=john_doe&company_index=company_vector
  
    """
    service = CompanySearchService(es)

    try:
        result = await service.get_tagged_companies(
            search_type=search_type,
            username=username,
            tag_name=tag_name,
            page=page,
            size=size,
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching tagged companies: {str(e)}")
    
@router.get("/search/get_user_tags")
async def get_user_tags(
    search_type: Literal["synonym", "vector"] = Query(
        ...,
        description="Type of search: 'synonym' for intelligent index, 'vector' for semantic index",
    ),
    username: str = Query(..., description="Username"),
    es=Depends(get_es_client),
):
    """
    Get all custom tags of the user

    """
    service = CompanySearchService(es)

    try:
        result = await service.get_user_tags(search_type=search_type, username=username)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching user tags: {str(e)}")

