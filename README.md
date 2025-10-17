#  Running the Project (Docker)

### 1 ADD csv files from email

company_sorted.csv and custom_tags_demo.csv
 \company_search\logstash\data\     --Stores company and tag csv
keep the csv git directly in the logstash\data folder

### 2 Add open api key  from email to .env


### 3 Build and Start
```bash
docker compose build
docker compose up -d
```
once elasticsearch container is up and running,logstash will ingest company intelligent index for synonym seach
 
to ingest vector index data and demo custom tags for intelligent and vector index,
first get into the api container and then run python script,data ingestion will tage ariund 6 hrs,since vector embedding happens on fields- name,industry,locality,country
do not make changes to the open api key,as I have bought credits for vector embedding.enough credits to ingest the whole data once
```bash
docker exec -it company_search-api-1 /bin/bash
python scripts/custom_demo_tags.py 
python scripts/embed_and_ingest_vector.py 
```
http://localhost:9200       -elasticsearch
http://localhost:5601       -kibana    username:elastic  password:Harman@123
http://localhost:3000       -front end
http://localhost:8080/docs  -backend api

*Note*------Initially frontend filter components may take some time to load when the cluster is started for the first time as the pipeline workers are busy with the large data ingestion,once the data ingestion is complete,you will have a smooth experience
---

#  Company Search System (FastAPI + Elasticsearch + React)

This project is a **full-stack intelligent search system** for discovering company data — built with:
- **Backend:** FastAPI (Python), integrated with Elasticsearch for text and vector search.
- **Frontend:** React SPA (served via Nginx).
- **Infra:** Docker + Docker Compose for reproducible deployments.
- **Tests:** Pytest with async mocks for Elasticsearch & API validation.

---

##  Key Features

 Dual Search Engines:
- **Intelligent Search:** Fuzzy + synonym search powered by Elasticsearch’s text analysis.
- **Vector Search:** Semantic similarity search via embeddings.

 Tagging System:
- Users can tag companies and retrieve “tagged” entities.
- Tag aggregations are precomputed for quick lookup.

 Fully Containerized:
- ElasticSearch + FastAPI + Frontend + Nginx all run via `docker compose`.

 Ready for Scaling:
- Auto-load balancing for FastAPI containers.
- Elastic cluster expansion supported out of the box.

---

##  Architecture Overview

### Backend (FastAPI)
Located in `/app/`:
- **`search_service.py`** – Core logic for intelligent & vector search, tag aggregation, and fallback logic.
- **`search.py`** – API routes (`/api/v1/search/intelligent`, `/api/v1/search/vector`, etc.).
- **`schemas.py`** – Pydantic request/response models.
- **`logging_middleware.py`** – Adds request tracing, correlation IDs, and structured logs.
- **`config.py`** – Loads environment variables (Elasticsearch credentials, host URLs, etc.).

### Frontend (React)
Located in `/frontend/`:
- **`App.jsx`** & **`main.jsx`** – Handle company search input, results display, and API interactions.
- **Uses** `/api/v1/...` routes proxied by **nginx**.

### Infrastructure
- **`Dockerfile`** – Builds the FastAPI app image.
- **`docker-compose.yml`** – Runs API, Elasticsearch, and Nginx.
- **`docker-compose.with-frontend.yml`** – Adds frontend build process and static hosting.
- **`nginx.conf`** – Proxies `/api/` to backend and serves frontend assets.
- **`.env`** – Environment configuration for Docker.

### Tests
Located in `/tests/`:
- **`test_health.py`** – Confirms `/healthz` returns `{ "status": "ok" }`.
- **`test_search_service.py`** – Validates intelligent/vector search, tagged companies, and user tag aggregation.

---

##  Environment Variables

These are loaded from `.env` (via `config.py`):

| Variable | Description | Example |
|-----------|--------------|----------|
| `APP_NAME` | Application name | `company-search` |
| `APP_PORT` | Port to run FastAPI | `8080` |
| `ES_HOST` | Elasticsearch host URL | `http://es:9200` |
| `ES_USERNAME` | (optional) ES username | `elastic` |
| `ES_PASSWORD` | (optional) ES password | `changeme` |
| `ES_INTELLIGENT_INDEX` | Text-based index name | `company_intelligent` |
| `ES_VECTOR_INDEX` | Vector index name | `company_vector` |
| `OPENAI_API_KEY` | Key for vector embeddings | `<your key>` |
| `LOG_LEVEL` | Logging level | `INFO` |

---
