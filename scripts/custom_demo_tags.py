#!/usr/bin/env python3
import pandas as pd
from datetime import datetime
from elasticsearch import Elasticsearch, helpers
import os

# ===== CONFIG =====
CSV_FILE = "/app/logstash/data/custom_tags_demo.csv"

# Environment variables (fallbacks provided)
ES_HOST = os.getenv("ES_HOST", os.getenv("ES_URL", "http://elasticsearch:9200"))
ES_USER = os.getenv("ES_USERNAME", os.getenv("ES_USER", "elastic"))
ES_PASS = os.getenv("ES_PASSWORD", os.getenv("ES_PASS", "Harman@123"))

# Elasticsearch indices
INDEX_INTELLIGENT = "company_tags_intelligent"
INDEX_VECTOR = "company_tags_vector"

# ===== Elasticsearch client =====
es = Elasticsearch(
    ES_HOST,
    basic_auth=(ES_USER, ES_PASS),
    verify_certs=False
)

# ===== Read CSV with defined data types =====
df = pd.read_csv(
    CSV_FILE,
    usecols=["username", "email", "tag_name", "company_id"],
    dtype={
        "username": "string",
        "email": "string",
        "tag_name": "string",
        "company_id": "string"
    }
)

# ===== Clean and fill missing data =====
df = df.fillna("")  # replace NaN with empty string

# ===== Add tag_id and tagged_at =====
df["tag_id"] = (
    df["username"].str.lower().str.strip().str.replace(" ", "_")
    + "_" +
    df["tag_name"].str.lower().str.strip().str.replace(" ", "_")
    + "_" +
    df["company_id"].str.lower().str.strip().str.replace(" ", "_")
)
df["tagged_at"] = datetime.utcnow().isoformat()

# ===== Convert to list of dicts =====
docs = df.to_dict(orient="records")

# ===== Bulk index to Elasticsearch =====
def bulk_index(docs, index_name):
    if not docs:
        print(f"No documents to index into {index_name}")
        return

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

# ===== Index into both indices =====
bulk_index(docs, INDEX_INTELLIGENT)
bulk_index(docs, INDEX_VECTOR)

print("Done! CSV data successfully indexed to both indices.")
