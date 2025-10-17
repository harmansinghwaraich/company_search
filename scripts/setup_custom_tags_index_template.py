import asyncio
from elasticsearch import AsyncElasticsearch

# Index template for company_tags indices
INDEX_TEMPLATE = {
    "index_patterns": ["company_tags*"],
    "template": {
        "settings": {
            "number_of_shards": 1,
            "number_of_replicas": 0
        },
        "mappings": {
            "properties": {
              "tag_id": {
                    "type": "keyword"
                },
                "username": {
                    "type": "keyword"
                },
                "email": {
                    "type": "keyword"
                },
                "tag_name": {
                    "type": "text",
                    "fields": {
                        "keyword": {"type": "keyword"}
                    }
                },
                "company_id": {
                    "type": "keyword"
                },
                "tagged_at": {
                    "type": "date",
                    "format": "strict_date_optional_time"
                }
            }
        }
    },
    "priority": 100,
    "version": 1,
    "_meta": {
        "description": "Template for company_tags indices with user tagging info"
    }
}


async def setup_index_template():
    es = AsyncElasticsearch(
        "http://elasticsearch:9200",
        basic_auth=("elastic", "Harman@123"),
        verify_certs=False
    )

    template_name = "company_tags_template"

    try:
        # Check if the template already exists
        try:
            await es.indices.get_index_template(name=template_name)
            print(f"Index template '{template_name}' already exists. Skipping creation.")
            return
        except Exception:
            print(f"Creating index template '{template_name}'...")

        # Create or update the template
        await es.indices.put_index_template(name=template_name, body=INDEX_TEMPLATE)
        print(f"Template '{template_name}' created/updated successfully")

        # Verify template creation
        info = await es.indices.get_index_template(name=template_name)
        patterns = info["index_templates"][0]["index_template"]["index_patterns"]
        settings = info["index_templates"][0]["index_template"]["template"].get("settings", {}) or {}
        index_settings = settings.get("index", settings)  # handle both shapes

        shards = index_settings.get("number_of_shards", "N/A")
        replicas = index_settings.get("number_of_replicas", "N/A")
        print(f"Index patterns: {patterns}")
        print(f"Shards: {shards}, Replicas: {replicas}")
   

        # Test with sample index
        test_index = "company_tags_test"
        if await es.indices.exists(index=test_index):
            await es.indices.delete(index=test_index)
        await es.indices.create(index=test_index)
        print(f"Test index '{test_index}' created successfully")

        # Verify template applied
        test_settings = await es.indices.get_settings(index=test_index)
        shards = test_settings[test_index]["settings"]["index"]["number_of_shards"]
        replicas = test_settings[test_index]["settings"]["index"]["number_of_replicas"]
        print(f"Applied template settings → Shards: {shards}, Replicas: {replicas}")

        # Clean up
        await es.indices.delete(index=test_index)
        print(f"Cleaned up test index '{test_index}'")

    except Exception as e:
        print(f"Error setting up template: {e}")
    finally:
        await es.close()


async def main():
    print("Setting up index template for company_tags indices...")
    print("=" * 60)
    await setup_index_template()
    print("=" * 60)
    print("Index template setup completed successfully!")
    print("This template applies to all indices starting with 'company_tags'.")


if __name__ == "__main__":
    asyncio.run(main())
