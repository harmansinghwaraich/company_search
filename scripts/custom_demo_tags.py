#!/usr/bin/env python3
import pandas as pd
from datetime import datetime
from elasticsearch import Elasticsearch, helpers
import os

# ===== CONFIG =====
CSV_FILE = "/app/logstash/data/custom_tags_demo.csv"
ES_HOST      = os.getenv("ES_HOST", os.getenv("ES_URL", "http://elasticsearch:9200"))
ES_USER     = os.getenv("ES_USERNAME", os.getenv("ES_USER", "elastic"))
ES_PASS     = os.getenv("ES_PASSWORD", os.getenv("ES_PASS", "Harman@123"))
INDEX_INTELLIGENT = "company_tags_intelligent"
INDEX_VECTOR = "company_tags_vector"

# ===== Elasticsearch client =====
es = Elasticsearch(
    ES_HOST,
    basic_auth=(ES_USER, ES_PASS),
    verify_certs=False
)

# ===== Read CSV and select columns =====
df = pd.read_csv(CSV_FILE, usecols=["username", "email", "tag_name", "company_id"])

# ===== Add tag_id and tagged_at =====
df["tag_id"] = df["username"].astype(str) + "_" + df["tag_name"].astype(str) + "_" + df["company_id"].astype(str)
df["tagged_at"] = datetime.utcnow().isoformat()

# ===== Prepare documents =====
docs = df.to_dict(orient="records")

# ===== Bulk index to Elasticsearch =====
def bulk_index(docs, index_name):
    actions = [
        {
            "_op_type": "index",
            "_index": index_name,
            "_id": doc["tag_id"],
            "_source": doc
        }
        for doc in docs
    ]
    helpers.bulk(es, actions)
    print(f"Indexed {len(docs)} docs into {index_name}")

# ===== Index to both indices =====
bulk_index(docs, INDEX_INTELLIGENT)
bulk_index(docs, INDEX_VECTOR)

print("Done!")
