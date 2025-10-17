#  Scaling and Performance Strategy

The **Company Search System** is built to scale smoothly both **vertically** (bigger servers) and **horizontally** (more nodes), across its FastAPI backend, Elasticsearch cluster, and Nginx-served React frontend.

This document explains **how the system handles 10× load** and the strategies to keep it fast, reliable, and cost-efficient.

---

##  1. Backend Scaling Strategy

### A. Stateless API Containers
- Each FastAPI container is **stateless** — no session data is stored in memory.
- Horizontal scaling is simple: just add more containers.
- Load balancing distributes incoming requests evenly (Docker Compose, Kubernetes, or a cloud LB).

### B. Load Balancing
- **Nginx** handles local load balancing for `/api/` routes.
- In production, use a cloud balancer (AWS ALB, GCP Load Balancer) in front of the API layer.
- Keep connection reuse (`keepalive`) enabled for Elasticsearch clients.
### C. Caching
- Add **Redis** (or Memcached) for:
  - API-level caching of popular queries.
  - Response caching for autocomplete and tag queries.
- Elasticsearch itself provides shard-level query cache for repeated searches.
###########################################################################################################################

##  1. Elasticsearch Scaling Strategy

### A. Cluster Topology
For 10× data and query load:
- Move from a single node → **3-node cluster** (1 master, 2 data) and keep in increasubg users as per user base.We can also add Coordinating node in the future
- Add replicas: `number_of_replicas: 1` for high availability.
- Use **dedicated roles**:
  - Masters handle coordination.
  - Data nodes handle search/index.
  - Optional ingest node for document preprocessing.

**Recommended config:**
| Parameter | Value |
|------------|-------|
| Nodes | 3 (1 master + 2 data) |
| Shards per index | 3 |
| Replicas | 1 |
| Ideal shard size | 20 – 50 GB |
| Refresh interval | 30 s (search-heavy) |

### B. Warm/Cold Architecture (ILM)
- Apply **Index Lifecycle Management**:
  - *Hot tier*: fresh, heavily queried data.
  - *Warm tier*: older indices with fewer queries.
  - *Cold tier*: read-only archives.

### C. Search Result improvement an

-Intelligent index using synonyms
 -Improve synonm list 
 -Improve the logic to build the es query to handle more user input scenarios to map to the right fields
 -Instead of using the above logic the build query,we can use LLM's to do that.

-Vector search using vetor embedding-
 -Use better embedding model
 -To improve result set ,in the es query apart from knn query do BM25 search on the knn query vector ids
 -fine tune knn query parameters for more accurate results
 -We can also use a hybrid approach of synonmn and vector search
 -Increase index replicas for availabilty
 -query input can also be normalised

### D. Index size
-Vector index size is 10-15x of the intelliegent index,so we can decide search approach depending on costing and available memory and ram.
-We can reduce vector size my reducing vector dim 
-Improve vector embedding based on model type.