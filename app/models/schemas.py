from typing import List, Optional, Dict, Any, Literal
from pydantic import BaseModel, Field, EmailStr
from datetime import datetime



class SearchRequest(BaseModel):
    query: Optional[str] = Field(default=None, description="free text across name and industry")
    industries: Optional[List[str]] = None
    cities: Optional[List[str]] = None
    states: Optional[List[str]] = None
    countries: Optional[List[str]] = None
    founding_year_from: Optional[int] = None
    founding_year_to: Optional[int] = None
    shared_tags: Optional[List[str]] = None
    page: int = 1
    size: int = 20
    sort_by: Optional[str] = None
    sort_order: str = Field(default="desc", pattern="^(asc|desc)$")


class SearchHit(BaseModel):
    id: str
    score: Optional[float] = None
    source: Dict[str, Any]


class SearchResponse(BaseModel):
    total: int
    page: int
    size: int
    hits: List[SearchHit]
    took_ms: int


class TagCompanyRequest(BaseModel):
    search_type: Literal["synonym", "vector"] = Field(
        ...,
        description="Type of search: 'synonym' for intelligent index, 'vector' for semantic index"
    )
    username: str = Field(..., min_length=1, max_length=100)
    email: EmailStr
    tag_name: str = Field(..., min_length=1, max_length=50)
    company_id: str = Field(..., min_length=1)
    
    
    class Config:
        json_schema_extra = {
            "example": {
                "search_type": "synonym",
                "username": "john_doe",
                "email": "john@example.com",
                "tag_name": "favorites",
                "company_id": "abc123"
            }
        }


class UntagCompanyRequest(BaseModel):
    search_type: Literal["synonym", "vector"] = Field(
        ...,
        description="Type of search: 'synonym' for intelligent index, 'vector' for semantic index"
    )
    username: str = Field(..., min_length=1, max_length=100)
    tag_name: str = Field(..., min_length=1, max_length=50)
    company_id: str = Field(..., min_length=1)
    
    class Config:
        json_schema_extra = {
            "example": {
                "search_type": "synonym",
                "username": "john_doe",
                "tag_name": "favorites",
                "company_id": "abc123"
            }
        }


class TaggedCompanyResponse(BaseModel):
    tag_id: str
    username: str
    tag_name: str
    company_id: str
    tagged_at: str
    company_info: Optional[dict] = None


class GetTaggedCompaniesResponse(BaseModel):
    success: bool
    total: int
    tags: List[TaggedCompanyResponse]
    










