import asyncio
import os
from elasticsearch import AsyncElasticsearch

# Resolve configuration from environment (works locally and in docker-compose)
ES_URL = os.getenv("ES_URL", os.getenv("ES_HOST", "http://elasticsearch:9200"))
ES_USER = os.getenv("ES_USER", os.getenv("ES_USERNAME", "elastic"))
ES_PASS = os.getenv("ES_PASS", os.getenv("ES_PASSWORD", "Harman@123"))
ES_VERIFY_SSL = os.getenv("ES_VERIFY_SSL", "false").lower() in ("1", "true", "yes")

# Allow overriding vector dims via env to match the embedding model in use
VECTOR_DIMS = int(os.getenv("VECTOR_DIMS", "1536"))

# Index template for company_vector indices (vector + standard fields)
INDEX_TEMPLATE = {
    "index_patterns": ["company_vector*"],
    "template": {
        "settings": {
            "number_of_shards": 5,
            "number_of_replicas": 0
        },
        "mappings": {
            "_source": {
            "excludes": ["vector_embedding"]
            },
            "properties": {
                "id": {"type": "keyword"},
                "name": {
                    "type": "text",
                    "fields": {"keyword": {"type": "keyword"}}
                },
                "domain": {"type": "keyword"},
                "industry": {
                    "type": "text",
                    "fields": {"keyword": {"type": "keyword"}}
                },
                "locality": {
                    "type": "text",
                    "fields": {"keyword": {"type": "keyword"}}
                },
                "city": {
                    "type": "text",
                    "fields": {"keyword": {"type": "keyword"}}
                },
                "state": {
                    "type": "text",
                    "fields": {"keyword": {"type": "keyword"}}
                },
                "country": {
                    "type": "text",
                    "fields": {"keyword": {"type": "keyword"}}
                },
                "year_founded": {"type": "integer"},
                "size_range": {"type": "keyword"},
                "current_employee_estimate": {"type": "integer"},
                "total_employee_estimate": {"type": "integer"},
                "linkedin_url": {"type": "keyword"},
                "shared_tags": {"type": "keyword"},
                "original_msg": {"type": "keyword"},
                # Optional: text we feed to the embedder (also useful for BM25)
                "embed_text": {"type": "text"},

                # Vector field for semantic search (defaults to 1536 dims for text-embedding-3-small)
                "vector_embedding": {
                    "type": "dense_vector",
                    "dims": VECTOR_DIMS,
                    "index": True,
                    "similarity": "cosine",
                    "index_options": {
                        "type": "hnsw",
                        "m": 16,
                        "ef_construction": 128
                    }
                }
            }
        }
    },
    "priority": 100,
    "version": 1,
    "_meta": {
        "description": "Template for company_vector indices with 1 shard, 0 replicas, and vector embeddings"
    }
}

async def setup_index_template():
    """Create/verify the index template for company_vector indices."""
    es = AsyncElasticsearch(ES_URL, basic_auth=(ES_USER, ES_PASS), verify_certs=ES_VERIFY_SSL)

    template_name = "company_vector_template"
    try:
        # Check if template exists
        try:
            await es.indices.get_index_template(name=template_name)
            print(f"✓ Index template '{template_name}' already exists. Skipping creation.")
        except Exception:
            print(f"Creating index template '{template_name}'...")
            await es.indices.put_index_template(name=template_name, body=INDEX_TEMPLATE)
            print(f"✓ Template '{template_name}' created/updated successfully")

        # Verify
        info = await es.indices.get_index_template(name=template_name)
        t = info["index_templates"][0]["index_template"]
        print("\nTemplate verification:")
        print(f"- Name: {template_name}")
        print(f"- Index patterns: {t['index_patterns']}")
        settings = t["template"].get("settings", {})
        index_settings = settings.get("index", settings)
        print(f"- Number of shards: {index_settings.get('number_of_shards', 'N/A')}")
        print(f"- Number of replicas: {index_settings.get('number_of_replicas', 'N/A')}")

        # Smoke test: create a test index using the template
        test_index = "company_vector_test"
        print(f"\nTesting template with sample index '{test_index}'...")
        if await es.indices.exists(index=test_index):
            await es.indices.delete(index=test_index)
            print(f"Deleted existing test index '{test_index}'")

        await es.indices.create(index=test_index)
        print(f"Created test index '{test_index}'")

        idx_settings = await es.indices.get_settings(index=test_index)
        s = idx_settings[test_index]["settings"]["index"]
        print("✓ Template applied successfully!")
        print(f"  - Shards: {s['number_of_shards']}")
        print(f"  - Replicas: {s['number_of_replicas']}")

        # Clean up
        await es.indices.delete(index=test_index)
        print(f"Cleaned up test index '{test_index}'")

    finally:
        await es.close()

async def main():
    print("Setting up index template for company_vector indices...")
    print("=" * 60)
    await setup_index_template()
    print("\n" + "=" * 60)
    print("Index template setup completed successfully!")
    print("\nThis template will be applied to any index that starts with 'company_vector'")
    print("Features:")
    print("- 5 primary shard, 0 replicas")
    print("- HNSW kNN enabled for vector search (cosine)")
    print("- 'Vector_embedding' dense_vector (1536 dims) + optional 'embed_text' for BM25 hybrid")

if __name__ == "__main__":
    asyncio.run(main())
