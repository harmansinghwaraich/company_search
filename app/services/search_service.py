from typing import Any, Dict, List, Optional
from elasticsearch import AsyncElasticsearch
import re
import math
from datetime import datetime
from ..config import settings
from ..logging_config import get_logger
from ..models.schemas import SearchRequest, SearchResponse, SearchHit


class CompanySearchService:
    def __init__(self, es: AsyncElasticsearch) -> None:
        self._es = es
        self._vector_index = getattr(settings, 'es_vector_index', 'company_vector')
        self._intelligent_index = getattr(settings, 'es_intelligent_index', 'company_intelligent')
        self._logger = get_logger("service.search")
        self._tags_vector_index = getattr(settings, 'es_tags_vector_index', 'company_tags_vector')
        self._tags_intelligent_index = getattr(settings, 'es_tags_intelligent_index', 'company_tags_intelligent')


    # ==================== NEW: INTELLIGENT SEARCH ====================
    
    async def intelligent_search(self, request: SearchRequest) -> SearchResponse:
        """
        Enhanced search with natural language understanding, semantic and fuzzy matching
        Uses the intelligent index with synonym analyzers
        """
        # Parse natural language query
        parsed = self._parse_natural_query(request.query or "")
        print("[intelligent] parsed_query:", parsed)
        
        # Build intelligent query
        query = self._build_intelligent_query(request, parsed)

        sort_clause: Optional[List[Dict[str, Any]]] = None

        if request.sort_by:
            if request.sort_by == "relevance":
                # Default Elasticsearch sorting (by _score)
                sort_clause = None  
            elif request.sort_by == "size":
                sort_clause = [{"current_employee_estimate": {"order": request.sort_order}}]
            elif request.sort_by == "name":
                sort_clause = [{"name.keyword": {"order": request.sort_order}}]  # Always ascending for name
            else:
                # Fallback: use the provided field directly
                sort_clause = [{request.sort_by: {"order": request.sort_order}}]
        else:
            # Default: relevance
            sort_clause = None


        from_ = max(0, (request.page - 1) * request.size)

        source_includes = [
            "id","name", "domain", "industry", "locality", "country",
            "year_founded", "founding_year", "size_range",  "current_employee_estimate","city","state",
        ]

        # Use intelligent index
        print("[intelligent] es.search payload:", {
            "index": self._intelligent_index,
            "query": query,
            "sort": sort_clause,
            "from_": from_,
            "size": request.size,
            "_source": source_includes,
        })
        resp = await self._es.search(
            index=self._intelligent_index,
            query=query,
            sort=sort_clause,
            from_=from_,
            size=request.size,
            _source=source_includes,
        )

        total_hits = resp["hits"]["total"]["value"] if isinstance(resp.get("hits", {}).get("total"), dict) else int(resp.get("hits", {}).get("total", 0))
        hits: List[SearchHit] = []
        for h in resp.get("hits", {}).get("hits", []):
            hits.append(
                SearchHit(
                    id=h.get("_id"),
                    score=h.get("_score"),
                    source=h.get("_source", {}),
                )
            )

        return SearchResponse(
            total=total_hits,
            page=request.page,
            size=request.size,
            hits=hits,
            took_ms=resp.get("took", 0),
        )
    
    def _parse_natural_query(self, query: str) -> Dict[str, Any]:
        """
        Parse natural language queries into structured intent
        
        Examples:
        - "tech companies in california" -> {industry_hints: ['tech'], location_hints: ['california']}
        - "IBM" -> {is_company_name: True}
        - "software firms" -> {industry_hints: ['tech']}
        """
        if not query:
            return {
                'original': '',
                'cleaned': '',
                'location_hints': [],
                'industry_hints': [],
                'is_company_name': False,
                'company_name_hints': [],  
            }
        
        query_lower = query.lower().strip()
        word_count = len(query.split())
        parsed = {
            'original': query,
            'cleaned': query_lower,
            'location_hints': [],
            'industry_hints': [],
            'is_company_name': False,
            'company_name_hints': [], 
        }

        # -------------------- Helper Functions ---------------------
        def _register_company_hint(hint: str):
            """Helper to register the found company hint."""
            if not hint:
                return
            hint = hint.strip().strip('.,')
            if not hint:
                return
            parsed['company_name_hints'].append(hint)
            # Remove hint from cleaned query (case-insensitive)
            parsed['cleaned'] = re.sub(re.escape(hint), '', parsed['cleaned'], flags=re.IGNORECASE).strip()


        # -------------------- Descriptive Word Detection --------------------
        # Detect company name search (short query, no descriptive words)
        # Robust descriptive-word regex (handles singular/plural and word boundaries)
        descriptive_pattern = re.compile(
            r'\b(?:companies?|firms?|business(?:es)?|organizations?|corporations?|'
            r'in|at|from|located\s+in|based\s+in|start[-\s]?ups?|start[-\s]?up)\b',
            flags=re.IGNORECASE
        )
        has_descriptive = bool(descriptive_pattern.search(query_lower))
        # If the query is short and has no descriptive words, assume it's a company name
        if word_count <= 3 and not has_descriptive:
            parsed['is_company_name'] = True
            return parsed
        # ------------------ COMPANY-NAME EXTRACTION (multiple patterns) ------------------

        # 1) business-word + (name|called|as|known as) -> "companies named Harman", "company as Harman"
        company_named_pattern = re.compile(
            r'\b(?:companies?|firms?|businesses?|startups?|company|firm)\s+'
            r'(?:name|named|called|as|known\s+as)\s+([A-Za-z0-9&\.\-\'\s]{1,80})(?=\s|,|;|\.|$)',
            flags=re.IGNORECASE
        )

        # 2) explicit verbs "named X" / "called X" (standalone)
        named_pattern = re.compile(
            r'\b(?:named|called)\s+([A-Za-z0-9&\.\-\'\s]+?)(?=\s+(?:located|in|based|from|within|,|;|\.|$))',
            flags=re.IGNORECASE
        )

        # 3) "company name X" or "company name: X" (noun form)
        company_name_noun_pattern = re.compile(
            r'\b(?:companies?|firms?|businesses?|company|firm)\s+name[:\s]+\s*([A-Za-z0-9&\.\-\'\s]{1,80})(?=\s|,|;|\.|$)',
            flags=re.IGNORECASE
        )

        # 4) guarded "as name X" or "name as X" but only extract when a business word is present
        #    (so "as name blue" won't trigger unless the query mentions company/firm/companies etc.)
        as_name_pattern = re.compile(
            r'\b(?:as\s+name|name\s+as)\s+([A-Za-z0-9&\.\-\'\s]{1,80})(?=\s|,|;|\.|$)',
            flags=re.IGNORECASE
        )


        # Try company-word + named/called/as first (strongest signal)
        m = company_named_pattern.search(query_lower)
        if m:
            _register_company_hint(m.group(1))
            parsed['is_company_name'] = True

        # Then try explicit "named X" / "called X" patterns
        else:
            m2 = named_pattern.search(query_lower)
            if m2:
                _register_company_hint(m2.group(1))
                parsed['is_company_name'] = True

        # Then check "company name X" noun-form
        if not parsed['company_name_hints'] and has_descriptive:
            m3 = company_name_noun_pattern.search(query_lower)
            if m3:
                _register_company_hint(m3.group(1))
                parsed['is_company_name'] = True

        # Finally, check "as name X" or "name as X" but only when query contains a business word
        if not parsed['company_name_hints'] and has_descriptive:
            m4 = as_name_pattern.search(query_lower)
            if m4:
                _register_company_hint(m4.group(1))
                parsed['is_company_name'] = True

       

            
        location_patterns = [
            # Verb/preposition-based
            r'\b(?:in|at|from|located\s+in|based\s+in)\s+([a-zA-Z\s,]+?)(?=\s+(?:companies|firms|businesses)|[.;]|$)',
            # Noun-based
                r'\b(?:city|state|country|nation)\s+(?:of\s+)?([a-zA-Z\s]+?)(?=\s|[.,;]|$)'

        ]
            
        for pattern in location_patterns:
            matches = re.finditer(pattern, query_lower, re.IGNORECASE)
            for match in matches:
                location = match.group(1).strip().rstrip(',').strip()
                if location and len(location) > 2 and location not in ['the', 'and', 'or', 'of']:
                    parsed['location_hints'].append(location)
                    # Remove location from cleaned query
                    parsed['cleaned'] = re.sub(re.escape(match.group(0)), '', parsed['cleaned'], flags=re.IGNORECASE).strip()
            
        # Extract industry hints

        industry_keywords = {
            'tech': [
                'tech', 'technology', 'software', 'it', 'information technology', 'digital',
                'computer software', 'information technology and services', 'i.t'
            ],
            'financial': [
                'financial', 'finance', 'banking', 'fintech', 'investment', 'financial services', 'wealth management'
            ],
            'healthcare': [
                'healthcare', 'medical', 'pharma', 'pharmaceutical', 'biotech', 'health',
                'medicine', 'hospital', 'hospital health care', 'medical devices', 'medical practice'
            ],
            'consulting': [
                'consulting', 'advisory', 'consultancy', 'professional services', 'management consulting'
            ],
            'manufacturing': [
                'manufacturing', 'industrial', 'production', 'factory', 'electrical', 'electronics',
                'electrical manufacturing', 'electronic manufacturing', 'industrial manufacturing'
            ],
            'retail': ['retail', 'commerce', 'e-commerce', 'ecommerce', 'shopping'],
            'media': ['media', 'advertising', 'marketing', 'communications', 'public relations', 'pr', 'media production', 'broadcast media', 'online media'],
            'education': ['education', 'learning', 'training', 'academic', 'university', 'school'],
            'energy': ['energy', 'oil', 'gas', 'utilities', 'power', 'renewable'],
            'automotive': ['automotive', 'car', 'vehicle', 'transportation', 'mobility'],
            'telecommunications': ['telecommunications', 'telecom', 'communications', 'wireless'],
            'aerospace': ['aerospace', 'aviation', 'defense', 'space', 'airlines', 'aviation', 'airline'],
            'construction': ['construction', 'building', 'real estate', 'property'],
            'hospitality': ['hospitality', 'hotel', 'tourism', 'travel', 'restaurant', 'leisure', 'travel & tourism', 'vacation', 'holiday'],
            'legal': ['legal', 'law', 'attorney', 'juridical', 'law practice', 'legal services'],
            'transportation': ['transportation', 'trucking', 'railroad', 'logistics'],
            'electronic': ['electrical', 'electronic', 'electrical manufacturing', 'electronic manufacturing', 'industrial manufacturing']
        }

        for industry_type, keywords in industry_keywords.items():
            for keyword in keywords:
                if re.search(rf'\b{re.escape(keyword)}\b', query_lower, flags=re.IGNORECASE):
                    if industry_type not in parsed['industry_hints']:
                        parsed['industry_hints'].append(industry_type)
            
        # Clean up - remove common words
        for word in ['companies', 'firms', 'businesses', 'organizations', 'corporations','company','startups','start-ups', 'firm', 'business', 'organization', 'corporation','startup','start-up','locations','industries','location','industry', 'with', 'as', 'and', 'the' ]:
            parsed['cleaned'] = re.sub(rf'\b{word}s?\b', '', parsed['cleaned'], flags=re.IGNORECASE)
            parsed['cleaned'] = re.sub(r'\s+', ' ', parsed['cleaned']).strip()
            
        return parsed
    
    def _build_intelligent_query(self, request: SearchRequest, parsed: Dict[str, Any]) -> Dict[str, Any]:
 
        must_filters: List[Dict[str, Any]] = []
        should: List[Dict[str, Any]] = []
        must_should: List[Dict[str, Any]] = []
        
        # -------------------- Handle Company Name Search --------------------
        if parsed.get('is_company_name', False) and parsed['original'] and not parsed['company_name_hints']:
            should.extend([
                {"term": {"name.keyword": {"value": parsed['original'], "boost": 10.0}}},
                {"match_phrase": {"name": {"query": parsed['original'], "boost": 8.0}}},
                {"match_phrase": {"name": {"query": parsed['original'], "boost": 7.0, "slop": 1}}},
                {"match": {"name": {"query": parsed['original'], "operator": "and", "boost": 6.0}}},
                {"match": {"name": {"query": parsed['original'],"boost": 5.0}}},
                {"match": {"name": {"query": parsed['original'], "fuzziness": "AUTO", "max_expansions": 50, "boost": 4.0}}},
                {"wildcard": {"name": {"value": f"*{parsed['original']}*", "boost": 3.0}}}
                
            ])
        
        # -------------------- Handle Company Name Hints --------------------
        # If company_name_hints are available, create queries for them
        for company_hint in parsed.get('company_name_hints', []):
            should.extend([
                # Exact match for company_name_hints
                {"term": {"name.keyword": {"value": company_hint, "boost": 10.0}}},
                {"match_phrase": {"name": {"query": company_hint, "boost": 8.0}}},
                {"match_phrase": {"name": {"query": company_hint, "boost": 7.0, "slop": 1}}},
                {"match": {"name": {"query": company_hint,"operator": "and", "boost": 6.0}}},
                {"match": {"name": {"query": company_hint, "boost": 5.0}}},
                
                # Fuzzy match for company_name_hints
                {"match": {"name": {"query": company_hint, "fuzziness": "AUTO", "max_expansions": 50, "boost": 4.0}}},
                # Wildcard for partial matches of company_name_hints
                {"wildcard": {"name": {"value": f"*{company_hint}*", "boost": 3.0}}},
               
            ])
        
        # -------------------- Handle Text Query (Non-Company Name) --------------------
        if request.query and not parsed['is_company_name'] and not parsed['company_name_hints']:
            should.append({
                "multi_match": {
                    "query": request.query,
                    "fields": ["name^3", "industry^2", "locality^1.5", "country"],
                    "type": "best_fields",
                    "fuzziness": "AUTO"
                }
            })
        
        # -------------------- Boost Results Matching Detected Locations --------------------
        for location in parsed.get('location_hints', []):
            should.append({
                "multi_match": {
                    "query": location.strip().rstrip(','),
                    "fields": ["locality^3", "country^2"],
                    "boost": 2.5
                }
            })
        
        # -------------------- Boost Results Matching Detected Industries --------------------
        for industry in parsed.get('industry_hints', []):
            should.append({
                "match": {"industry": {"query": industry, "boost": 2.5}}
            })
        
        # -------------------- Apply Explicit Filters from Request --------------------
        # Filter by industries
        if request.industries:
            industries_list = [i.strip() for i in request.industries] if request.industries else []
            must_should.append({"terms": {"industry.keyword": industries_list}})
        
        # Filter by cities
        if request.cities:
            cities_list = [c.strip() for c in request.cities] if request.cities else []
            must_should.append({"terms": {"city.keyword": cities_list}})

        # Filter by states
        if request.states:
            states_list = [c.strip() for c in request.states] if request.states else []
            must_should.append({"terms": {"state.keyword": states_list}})

        # Filter by countries
        if request.countries:
            countries_list = [c.strip() for c in request.countries] if request.countries else []
            must_should.append({"terms": {"country.keyword": countries_list}})
        
        # Filter by shared_tags
        if request.shared_tags:
            must_should.append({"terms": {"shared_tags": request.shared_tags}})

        # Filter by founding year range
        if request.founding_year_from is not None or request.founding_year_to is not None:
            range_q: Dict[str, Any] = {}
            if request.founding_year_from is not None:
                range_q["gte"] = request.founding_year_from
            if request.founding_year_to is not None:
                range_q["lte"] = request.founding_year_to
            must_should.append({"range": {"year_founded": range_q}})
        # -------------------- Build Final Query --------------------
        bool_query: Dict[str, Any] = {}
        if should:
            bool_query["should"] = should
            bool_query["minimum_should_match"] = 1

        if must_should:
            must_filters.append({
                "bool": {
                    "should": must_should,
                    "minimum_should_match": 1
                }
            })
        if must_filters:
            bool_query["must"] = must_filters
        # If bool_query is still empty, fallback to match_all
        if not bool_query:
            return {"match_all": {}}
        return {"bool": bool_query}

    # ==================== END: INTELLIGENT SEARCH ====================

    # ==================== VECTOR SEARCH ====================
    async def vector_search(self, request: SearchRequest) -> SearchResponse:
        """
        Semantic search using OpenAI embeddings
        """
        from openai import AsyncOpenAI
        from ..config import settings

        if request.sort_by:
            if request.sort_by == "relevance":
                # Default Elasticsearch sorting (by _score)
                sort_clause = None  
            elif request.sort_by == "size":
                sort_clause = [{"current_employee_estimate": {"order": request.sort_order}}]
            elif request.sort_by == "name":
                sort_clause = [{"name.keyword": {"order": request.sort_order}}]  # Always ascending for name
            else:
                # Fallback: use the provided field directly
                sort_clause = [{request.sort_by: {"order": request.sort_order}}]
        else:
            # Default: relevance
            sort_clause = None
        from_ = max(0, (request.page - 1) * request.size)
        # Build filters
        filter_clauses = []
        if request.industries:
            filter_clauses.append({"terms": {"industry.keyword": request.industries}})
        if request.cities:
            filter_clauses.append({"terms": {"city.keyword": request.cities}})
        if request.states:
            filter_clauses.append({"terms": {"state.keyword": request.states}})
        if request.countries:
            filter_clauses.append({"terms": {"country.keyword": request.countries}})
        if request.shared_tags:
            filter_clauses.append({"terms": {"shared_tags": request.shared_tags}})
        if request.founding_year_from or request.founding_year_to:
            range_q = {}
            if request.founding_year_from:
                range_q["gte"] = request.founding_year_from
            if request.founding_year_to:
                range_q["lte"] = request.founding_year_to
            filter_clauses.append({"range": {"year_founded": range_q}})


        if request.query:
            # Initialize OpenAI client           
            client = AsyncOpenAI(api_key=settings.openai_api_key)
    
            try:
                # Generate query embedding
                response = await client.embeddings.create(
                    input=request.query,
                    model="text-embedding-3-small"
               )
        
                query_vector = response.data[0].embedding
                norm = math.sqrt(sum(x * x for x in query_vector)) or 1.0
                query_vector = [x / norm for x in query_vector]
        
            except Exception as e:
                print(f"Error generating embedding: {e}")
                return await self.intelligent_search(request)  # Fallback
            # ANN parameters
            candidate_multiplier = 5
            max_candidates = 200
            k = min(max_candidates, max(request.size * candidate_multiplier, request.size))
            # Build KNN query
            knn_query = {
                "field": "vector_embedding",
                "query_vector": query_vector,
                "k": k,
                "num_candidates": 100
            }
            if filter_clauses:
               knn_query["filter"] = {"bool": {"filter": filter_clauses}}

            resp = await self._es.search(
                index=self._vector_index,
                knn=knn_query,
                from_=from_,
                size=k,
                _source=["id","name", "domain", "industry", "locality", "country", 
                    "year_founded", "size_range", "current_employee_estimate", "city", "state"]
            )
            # Execute search
            print("[vector] es.search payload:", {
                "index": self._vector_index,
                "knn": knn_query,
                "from_": from_,
                "size": request.size,
                "_source": [
                  "name", "domain", "industry", "locality", "country",
                  "year_founded", "size_range", "current_employee_estimate", "city", "state"
                ]
            })
        else:
            # --- Basic bool filter search ---
            query_body = {
                "bool": {}
            }

            if filter_clauses:
                query_body = {"bool": {"filter": filter_clauses}}
            else:
                query_body = {"match_all": {}}

            resp = await self._es.search(
                index=self._vector_index,
                query=query_body,
                from_=from_,
                size=request.size,
                _source=[
                    "id", "name", "domain", "industry", "locality", "country",
                    "year_founded", "size_range", "current_employee_estimate", "city", "state"
                ]
            )
    
        
    
            # Execute search
            print("[vector] es.search payload:", {
                "index": self._vector_index,
                "query": query_body,
                "from_": from_,
                "size": request.size,
                "_source": [
                  "name", "domain", "industry", "locality", "country",
                  "year_founded", "size_range", "current_employee_estimate", "city", "state"
                ]
            })

    
        # Format response
        total_hits = resp["hits"]["total"]["value"]
        hits = []
        for h in resp.get("hits", {}).get("hits", []):
            hits.append(SearchHit(
                id=h.get("_id"),
                score=h.get("_score"),
                source=h.get("_source", {})
            ))
    
        return SearchResponse(
            total=total_hits,
            page=request.page,
            size=request.size,
            hits=hits,
            took_ms=resp.get("took", 0)
        )

    # ==================== Global filters ====================
    async def get_filter_values(
        self, 
        request: SearchRequest, 
        search_type: str
    ) -> Dict[str, Any]:
        """
        Get aggregated filter values from the appropriate index based on search_type
        
        Args:
            request: SearchRequest with optional filters to narrow down aggregations
            search_type: "synonym" for intelligent index, "vector" for vector index
            
        Returns:
            Dictionary with aggregated filter options
        """
        # Select index based on search_type
        if search_type == "synonym":
            index_name = self._intelligent_index
        elif search_type == "vector":
            index_name = self._vector_index
        else:
            raise ValueError(f"Invalid search_type: {search_type}. Must be 'synonym' or 'vector'")
        
        # Build base query for filtering aggregations
        query = self._build_filter_query(request)
        
        # Define aggregations
        aggs = {
            "industry_agg": {
                "terms": {
                    "field": "industry.keyword",
                    "size": 150
                }
            },
            "city_agg": {
                "terms": {
                    "field": "city.keyword",
                    "size": 200
                }
            },
            "state_agg": {
                "terms": {
                    "field": "state.keyword",
                    "size": 200
                }
            },
            "country_agg": {
                "terms": {
                    "field": "country.keyword",
                    "size": 236
                }
            },
            "year_founded_agg": {
                "terms": {
                    "field": "year_founded",
                    "size": 234,
                    "order": {
                        "_key": "desc"
                    }
                }
            },
            "size_range_agg": {
                "terms": {
                    "field": "size_range",
                    "size": 8
                }
            },
            "shared_tags_agg": {
                "terms": {
                    "field": "shared_tags",
                    "size": 20
                }
            }
        }
        
        # Execute search with aggregations
        print("[filters] es.search payload:", {
            "index": index_name,
            "query": query,
            "size": 0,
            "aggs": aggs
        })
        resp = await self._es.search(
            index=index_name,
            query=query,
            size=0,  # Don't need actual documents, just aggregations
            aggs=aggs
        )
        
        # Format aggregation results
        filters = {
            "industries": self._format_aggregation(resp, "industry_agg"),
            "cities": self._format_aggregation(resp, "city_agg"),
            "states": self._format_aggregation(resp, "state_agg"),
            "countries": self._format_aggregation(resp, "country_agg"),
            "founding_years": self._format_aggregation(resp, "year_founded_agg"),
            "size_ranges": self._format_aggregation(resp, "size_range_agg"),
            "shared_tags": self._format_aggregation(resp, "shared_tags_agg")
        }
        
        return filters
    
    
    def _build_filter_query(self, request: SearchRequest) -> Dict[str, Any]:
        """
        Build query for filtering aggregations based on request parameters
        """
        filter_clauses = []
        
        
        # Filter by industries
        if request.industries:
            filter_clauses.append({"terms": {"industry.keyword": request.industries}})
        
        # Filter by cities
        if request.cities:
            filter_clauses.append({"terms": {"city.keyword": request.cities}})
        
        # Filter by locations
        if request.states:
            filter_clauses.append({"terms": {"state.keyword": request.states}})
        
        # Filter by locations
        if request.countries:
            filter_clauses.append({"terms": {"country.keyword": request.countriess}})
        
        # Filter by founding year range
        if request.founding_year_from is not None or request.founding_year_to is not None:
            range_q: Dict[str, Any] = {}
            if request.founding_year_from is not None:
                range_q["gte"] = request.founding_year_from
            if request.founding_year_to is not None:
                range_q["lte"] = request.founding_year_to
            filter_clauses.append({"range": {"year_founded": range_q}})
        
        # Return appropriate query
        if filter_clauses:
            return {"bool": {"filter": filter_clauses}}
        else:
            return {"match_all": {}}
    
    
    def _format_aggregation(self, response: Dict[str, Any], agg_name: str) -> List[Dict[str, Any]]:
        """
        Format Elasticsearch aggregation results into a clean list
        """
        buckets = response.get("aggregations", {}).get(agg_name, {}).get("buckets", [])
        
        return [
            {
                "key": bucket["key"],
                "count": bucket["doc_count"]
            }
            for bucket in buckets
        ]

    # ==================== Custom Company tagging ====================
    async def tag_company(
        self,
        search_type: str,
        username: str,
        email: str,
        tag_name: str,
        company_id: str,
    ) -> Dict[str, Any]:
        """
        Tag a company for a user
        
        Creates a document in company_tags index with custom ID: {username}_{tag_name}
        """
      
        if search_type == "synonym":
            index_name = self._tags_intelligent_index
        elif search_type == "vector":
            index_name = self._tags_vector_index
        else:
            raise ValueError(f"Invalid search_type: {search_type}. Must be 'synonym' or 'vector'")
        # Create document ID as username_tagname
        tag_id = f"{username}_{tag_name}_{company_id}".lower().replace(" ", "_")
        
        # Prepare tag document
        tag_doc = {
            "tag_id": tag_id,
            "username": username,
            "email": email,
            "tag_name": tag_name,
            "company_id": company_id,
            "tagged_at": datetime.utcnow().isoformat()
        }
        
        # Check if tag already exists
        try:
            existing = await self._es.get(index=index_name, id=tag_id)
            # Tag exists, update it
            await self._es.update(index=index_name, id=tag_id, doc=tag_doc)
            message = "Company tag updated successfully"
        except Exception:
            # Tag doesn't exist, create it
            await self._es.index(index=index_name, id=tag_id, document=tag_doc)
            message = "Company tagged successfully"
        
        return {
            "success": True,
            "message": message,
            "tag_id": tag_id,
            "tag": tag_doc
        }
    
    
    async def untag_company(self, search_type: str, username: str, tag_name: str, company_id: str) -> Dict[str, Any]:
        """
        Remove a tag from a company
        
        Deletes the tag document from company_tags index
        """
        tag_id = f"{username}_{tag_name}_{company_id}".lower().replace(" ", "_")

        if search_type == "synonym":
            index_name = self._tags_intelligent_index
        elif search_type == "vector":
            index_name = self._tags_vector_index
        else:
            raise ValueError(f"Invalid search_type: {search_type}. Must be 'synonym' or 'vector'")

        try:
            # Delete the tag document
            await self._es.delete(index=index_name, id=tag_id)
            
            return {
                "success": True,
                "message": "Company untagged successfully",
                "tag_id": tag_id
            }
        except Exception as e:
            # Check if it's a not found error
            if "not_found" in str(e).lower():
                raise Exception(f"Tag with ID '{tag_id}' not found")
            raise e
    
    
    async def get_tagged_companies(
        self,
        search_type: str,
        username: str,
        page: int,
        size: int,
        tag_name: Optional[str]= None,
    ) -> Dict[str, Any]:
        """
        Get all tagged companies with their full information
        
        1. Fetches tags from company_tags index (with optional filters)
        2. Extracts company IDs
        3. Fetches full company details from specified company index
        4. Combines tag info with company info
        """
        # Build query for company_tags index
        must_clauses = []
        
        if username:
            must_clauses.append({"term": {"username": username}})
        
        if tag_name:
            must_clauses.append({"term": {"tag_name.keyword": tag_name}})
        
        # Query for tags
        tags_query = {
            "bool": {"must": must_clauses}
        } if must_clauses else {"match_all": {}}
        
        if search_type == "synonym":
            index_name = self._tags_intelligent_index
        elif search_type == "vector":
            index_name = self._tags_vector_index
        else:
            raise ValueError(f"Invalid search_type: {search_type}. Must be 'synonym' or 'vector'")
        # Fetch tags from company_tags index
        from_ = max(0, (page - 1) * size)
        tags_response = await self._es.search(
            index=index_name,
            query=tags_query,
            from_=from_,
            size=size,
            sort=[{"tagged_at": {"order": "desc"}}]
        )
        
        tags = []
        company_ids = []
        
        # Extract tags and company IDs
        for hit in tags_response.get("hits", {}).get("hits", []):
            tag_data = hit["_source"]
            tag_id = hit["_id"]
            company_id = tag_data.get("company_id")
            
            tags.append({
                "tag_id": tag_id,
                "username": tag_data.get("username"),
                "email": tag_data.get("email"),
                "tag_name": tag_data.get("tag_name"),
                "company_id": company_id,
                "tagged_at": tag_data.get("tagged_at")
            })
            
            if company_id:
                company_ids.append(company_id)
        
        # If no tags found, return early
        if not company_ids:
            return {
                "success": True,
                "total": 0,
                "tags": []
            }
        
        # Fetch company details from specified company index
        # Use IDs query to fetch multiple companies at once
        # Determine which company index to use based on search_type
        company_index = self._intelligent_index if search_type == "synonym" else self._vector_index
        companies_response = await self._es.search(
            index=company_index,
            query={
                "ids": {
                    "values": company_ids
                }
            },
            size=len(company_ids),
            _source=["name", "domain", "industry", "locality", "city", "state", 
                    "country", "year_founded", "size_range", "current_employee_estimate"]
        )
        
        # Create a map of company_id -> company_info
        company_map = {}
        for hit in companies_response.get("hits", {}).get("hits", []):
            company_map[hit["_id"]] = hit.get("_source", {})
        
        # Combine tag info with company info
        for tag in tags:
            company_id = tag["company_id"]
            tag["company_info"] = company_map.get(company_id, None)
        
        return {
            "success": True,
            "total": len(tags),
            "tags": tags
        }

    async def get_user_tags(self, search_type: str, username: Optional[str]) -> Dict[str, Any]:
        """
        Get user's unique tag names (aggregated)
        """
        must_clauses = []
        if username:
            must_clauses.append({"term": {"username": username}})

        tags_query = {"bool": {"must": must_clauses}} if must_clauses else {"match_all": {}}

        # Select index based on search type
        if search_type == "synonym":
            index_name = self._tags_intelligent_index
        elif search_type == "vector":
            index_name = self._tags_vector_index
        else:
            raise ValueError(f"Invalid search_type: {search_type}")

        # Aggregate tag names for user
        response = await self._es.search(
            index=index_name,
            query=tags_query,
            size=0,
            aggs={
                "unique_tags": {
                    "terms": {"field": "tag_name.keyword", "size": 100,"order": { "_key": "asc" }}
                }
            },
        )

        buckets = response.get("aggregations", {}).get("unique_tags", {}).get("buckets", [])
        tags = [{"tag_name": b["key"], "count": b["doc_count"]} for b in buckets]

        return {"success": True, "username": username, "tags": tags}
        


