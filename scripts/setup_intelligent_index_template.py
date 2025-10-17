import asyncio
import ssl
from elasticsearch import AsyncElasticsearch
import json

# Index template for company_intelligent indices
INDEX_TEMPLATE = {
  "index_patterns": ["company_intelligent*"],
  "template": {
    "settings": {
      "number_of_shards": 1,
      "number_of_replicas": 1,
      "analysis": {
        "filter": {
          "asciifolding_filter": {
            "type": "asciifolding",
            "preserve_original": False
          },
          "edge_ngram_filter": {
            "type": "edge_ngram",
            "min_gram": 2,
            "max_gram": 20
          },
          "industry_synonym_filter": {
            "type": "synonym_graph",
            "synonyms": [
              "software,computer software,information technology,it,tech,technology,information technology and services,i.t",
              "financial,finance,banking,fintech,financial services,investment,wealth management",
              "healthcare,medical,pharma,pharmaceutical,health,biotechnology,biotech,medicine,hospital,hospital health care,medical devices,medical practice",
              "consulting,advisory,professional services,consultancy,management consulting",
              "manufacturing,industrial,production,factory",
              "retail,commerce,e-commerce,ecommerce,shopping",
              "media,advertising,marketing,communications,public relations,pr",
              "education,learning,training,academic,university,school",
              "energy,oil,gas,utilities,power,renewable",
              "automotive,car,vehicle,transportation,mobility",
              "telecommunications,telecom,communications,wireless",
              "aerospace,aviation,defense,space,airlinesaviation,airline,airlines",
              "construction,building,real estate,property",
              "hospitality,hotel,tourism,travel,restaurant,leisure,travel & tourism,vacation,holiday",
              "legal,law,attorney,juridical,law practice,legal services,media production,broadcast media,online media",
              "transportationtruckingrailroad,transportation,trucking,railroad,logistics",
              "electricalelectronic,electrical manufacturing,electronic manufacturing,industrial manufacturing,electrical,electronics",
              "finance,banking,fintech"
            ]
          },
          "city_synonym_filter": {
            "type": "synonym_graph",
            "synonyms": [    
               "new york, nyc, new york city",
               "los angeles, la, l.a.",
               "san francisco, sf, san fran, bay area, sf bay area",
               "washington dc, washington d.c., dc",
               "boston, beantown",
               "chicago, chi-town",
               "austin, atx",
               "houston, h-town",
               "dallas, d-town",
               "atlanta, hotlanta",
               "miami, mia",
               "seattle, emerald city",
               "las vegas, vegas, sin city",
               "phoenix, phx",
               "philadelphia, philly",
               "detroit, motor city",
               "san diego, sd",
               "denver, mile high city",
               "minneapolis, twin cities",
               "st. paul, twin cities",
               "toronto, t-dot, six",
               "vancouver, yvr",
               "london, ld, the smoke",
               "paris, city of light",
               "berlin, ber",
               "mumbai, bombay",
               "bengaluru, bangalore",
               "delhi, new delhi",
               "hyderabad, hyd",
               "chennai, madras",
               "kolkata, calcutta",
               "pune, poona",
               "tokyo, edo",
               "osaka, oosaka",
               "beijing, peking",
               "shanghai, shang hai",
               "hong kong, hk",
              "singapore, sg"
            ]
          },

          "state_synonym_filter": {
            "type": "synonym_graph",
            "synonyms": [
                "california, ca, calif",
                # "new york state, nys, new york"
            ]
          },
          "country_synonym_filter": {
            "type": "synonym_graph",
            "synonyms": [
                "united states, usa, us, america, united states of america, u.s., u.s.a.",
                "united kingdom, uk, britain, great britain, england",
                "germany, deutschland",
                "france, french republic",
                # "canada, ca",
                "australia, au, oz",
                "india, bharat, hindustan",
                "china, prc, people's republic of china",
                "japan, nippon, nihon",
                "south korea, korea, republic of korea",
                "north korea, dprk, democratic people's republic of korea",
                "russia, russian federation",
                "brazil, brasil",
                "mexico, mx",
                "ireland, eire",
                # "singapore, sg",
                "uae, united arab emirates",
                "saudi arabia, ksa, kingdom of saudi arabia",
                "netherlands, holland",
                "spain, espana",
                "italy, italia",
                "switzerland, swiss confederation",
                "sweden, sverige",
                "norway, norge",
                "denmark, danmark",
                "finland, suomi",
                "argentina, ar",
                "turkey, türkiye",
                "south africa, rsa"
            ]
          },

          "company_synonym_filter": {
            "type": "synonym_graph",
            "synonyms": [
              "ibm,international business machines,i.b.m,i b m",
              "microsoft,msft,ms",
              "apple,apple inc,aapl",
              "google,alphabet,alphabet inc,googl",
              "amazon,amzn,aws",
              "facebook,meta,meta platforms,fb",
              "tesla,tsla",
              "netflix,nflx",
              "twitter,x,x corp",
              "ltd,l.t.d,limited",
              "private,pvt,p.v.t"
            ]
          }
        },
        "analyzer": {
          "index_analyzer": {
            "tokenizer": "standard",
            "filter": ["lowercase", "asciifolding_filter"]
          },
            "industry_analyzer": {
                "tokenizer": "standard",
                "filter": ["lowercase", "asciifolding_filter", "industry_synonym_filter"]
            },
            "city_analyzer": {
                "tokenizer": "standard",
                "filter": ["lowercase", "asciifolding_filter", "city_synonym_filter"]
            },
            "state_analyzer": {
                "tokenizer": "standard",
                "filter": ["lowercase", "asciifolding_filter", "state_synonym_filter"]
            },
            "locality_analyzer": {
                "tokenizer": "standard",
                "filter": ["lowercase", "asciifolding_filter", "city_synonym_filter","state_synonym_filter","country_synonym_filter"]
            },
           "company_analyzer": {
              "tokenizer": "standard",
              "filter": ["lowercase", "asciifolding_filter", "company_synonym_filter"]
           },
           "country_analyzer": {
              "tokenizer": "standard",
              "filter": ["lowercase", "asciifolding_filter", "country_synonym_filter"]
           },
          "autocomplete_analyzer": {
            "tokenizer": "standard",
            "filter": ["lowercase", "asciifolding_filter", "edge_ngram_filter"]
          }
        },
        "normalizer": {
          "keyword_normalizer": {
            "type": "custom",
            "filter": ["lowercase", "asciifolding_filter"]
          }
        }
      }
    },
    "mappings": {
      "properties": {
        "id": { "type": "keyword" },
        "name": {
          "type": "text",
          "analyzer": "index_analyzer",
          "search_analyzer": "company_analyzer",
          "fields": {
            "keyword": { "type": "keyword", "normalizer": "keyword_normalizer" },
            "autocomplete": { "type": "text", "analyzer": "autocomplete_analyzer", "search_analyzer": "company_analyzer" }
          }
        },
        "domain": { "type": "keyword" },
        "year_founded": { "type": "integer" },
        "industry": {
          "type": "text",
          "analyzer": "index_analyzer",
          "search_analyzer": "industry_analyzer",
          "fields": {
            "keyword": { "type": "keyword", "normalizer": "keyword_normalizer" }
          }
        },
        "size_range": {"type": "keyword"},
        "locality": {
          "type": "text",
          "analyzer": "index_analyzer",
          "search_analyzer": "locality_analyzer",
          "fields": {
            "keyword": { "type": "keyword", "normalizer": "keyword_normalizer" }
          }
        },
        "city": {
          "type": "text",
          "analyzer": "index_analyzer",
          "search_analyzer": "city_analyzer",
          "fields": {
            "keyword": { "type": "keyword", "normalizer": "keyword_normalizer" }
          }
        },
        "state": {
          "type": "text",
          "analyzer": "index_analyzer",
          "search_analyzer": "state_analyzer",
          "fields": {
            "keyword": { "type": "keyword", "normalizer": "keyword_normalizer" }
          }
        },
        "country": {
          "type": "text",
          "analyzer": "index_analyzer",
          "search_analyzer": "country_analyzer",
          "fields": {
            "keyword": { "type": "keyword", "normalizer": "keyword_normalizer" }
          }
        },
        "linkedin_url": { "type": "keyword" },
        "shared_tags": { "type": "keyword" },
        "current_employee_estimate": { "type": "integer" },
        "total_employee_estimate": { "type": "integer" }
      }
    }
  },
  "priority": 100,
  "composed_of": [],
  "version": 1,
  "_meta": {
    "description": "Template for company_intelligent indices with intelligent search capabilities"
  }
}



async def setup_index_template():
    """Set up the index template for company_intelligent indices"""
    
    # Create Elasticsearch client
    es = AsyncElasticsearch(
        "http://elasticsearch:9200",
        basic_auth=("elastic", "Harman@123"),
        verify_certs=False
    )
    
    try:
        template_name = "company_intelligent_template"
        
        # Check if template already exists
        try:
            await es.indices.get_index_template(name=template_name)
            print(f"✓ Index template '{template_name}' already exists. Skipping creation.")
            return
        except Exception:
            # Template doesn't exist, create it
            print(f"Creating index template '{template_name}'...")
        
        # Create or update the template
        await es.indices.put_index_template(name=template_name, body=INDEX_TEMPLATE)
        print(f"✓ Template '{template_name}' created/updated successfully")
        
        # Verify the template was created/updated
        template_info = await es.indices.get_index_template(name=template_name)
        print(f"\nTemplate verification:")
        print(f"- Name: {template_name}")
        print(f"- Index patterns: {template_info['index_templates'][0]['index_template']['index_patterns']}")
        
        # Get settings safely
        settings = template_info['index_templates'][0]['index_template']['template'].get('settings', {})
        index_settings = settings.get("index", settings)
        shards = index_settings.get('number_of_shards', 'N/A')
        replicas = index_settings.get('number_of_replicas', 'N/A')
        print(f"- Number of shards: {shards}")
        print(f"- Number of replicas: {replicas}")
        
        # Test by creating a sample index
        test_index = "company_intelligent_test"
        print(f"\nTesting template with sample index '{test_index}'...")
        
        # Check if test index exists and delete it
        if await es.indices.exists(index=test_index):
            await es.indices.delete(index=test_index)
            print(f"Deleted existing test index '{test_index}'")
        
        # Create test index (should use the template)
        await es.indices.create(index=test_index)
        print(f"Created test index '{test_index}'")
        
        # Get index settings to verify template was applied
        index_settings = await es.indices.get_settings(index=test_index)
        shards = index_settings[test_index]['settings']['index']['number_of_shards']
        replicas = index_settings[test_index]['settings']['index']['number_of_replicas']
        
        print(f"✓ Template applied successfully!")
        print(f"  - Shards: {shards}")
        print(f"  - Replicas: {replicas}")
        
        # Clean up test index
        await es.indices.delete(index=test_index)
        print(f"Cleaned up test index '{test_index}'")
        
    except Exception as e:
        print(f"Error setting up index template: {e}")
        raise
    finally:
        await es.close()


async def main():
    """Main function to set up the index template"""
    print("Setting up index template for company_intelligent indices...")
    print("=" * 60)
    
    await setup_index_template()
    
    print("\n" + "=" * 60)
    print("Index template setup completed successfully!")
    print("\nThis template will be applied to any index that starts with 'company_intelligent'")
    print("Features:")
    print("- 1 primary shards, 1 replicas")
    print("- Intelligent synonym matching for industries and locations")
    print("- Autocomplete support with edge ngrams")
    print("- Optimized field mappings for company data")


if __name__ == "__main__":
    asyncio.run(main())
