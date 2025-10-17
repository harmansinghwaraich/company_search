#!/usr/bin/env python3
import os
import time
import math
import json
import pandas as pd
import signal
import io, csv
import unicodedata
from openai import OpenAI
from elasticsearch import Elasticsearch
from elasticsearch.helpers import streaming_bulk
from tqdm import tqdm
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Iterable, Tuple, Optional

# ===== CONFIG (tune via environment variables) =====
ES_URL      = os.getenv("ES_HOST", os.getenv("ES_URL", "http://elasticsearch:9200"))
ES_USER     = os.getenv("ES_USERNAME", os.getenv("ES_USER", "elastic"))
ES_PASS     = os.getenv("ES_PASSWORD", os.getenv("ES_PASS", "Harman@123"))

INDEX       = os.getenv("ES_VECTOR_INDEX", "company_vector")
MODEL       = os.getenv("OPENAI_MODEL", "text-embedding-3-small")  # 1536 dims
CSV_FILE    = os.getenv("CSV_FILE_EMBED", "/app/logstash/data/companies_sorted.csv")

# Performance tuning
BATCH_SIZE  = int(os.getenv("BATCH_SIZE", "100"))        # docs per OpenAI request
MAX_WORKERS = int(os.getenv("MAX_WORKERS", "4"))         # number of parallel embedding requests
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "6"))         # retries for embed call
BACKOFF_BASE = float(os.getenv("BACKOFF_BASE", "2"))     # seconds base for exponential backoff

FAILED_LOG = os.getenv("FAILED_LOG", "failed_index.log")        # will contain ES error objects
DEAD_LETTER = os.getenv("DEAD_LETTER", "dead_letter.jsonl")     # original docs that failed

# Checkpoint (sincedb-like) configuration
CHECKPOINT_FILE = os.getenv("CHECKPOINT_FILE", "/app/logs/vector_ingest.checkpoint")
# Save checkpoint after at least this many newly committed rows
CHECKPOINT_INTERVAL = int(os.getenv("CHECKPOINT_INTERVAL", "1000"))

# OpenAI client (must set OPENAI_API_KEY in env)
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    raise SystemExit("Missing OPENAI_API_KEY environment variable. Export it before running.")
client = OpenAI(api_key=OPENAI_API_KEY)

# Elasticsearch client
es = Elasticsearch(ES_URL, basic_auth=(ES_USER, ES_PASS), verify_certs=False)

# ===== helper utils =====
def clean_string(s,remove_chars=None):
    if pd.isna(s):
        return None
    s = str(s).strip()
    # Unicode normalization (transliteration / ASCII folding) eg:"locality": "hyderābād, telangana, india","id": "464134"
    # Step 1: Normalize (NFKD)
    # "München" -> "München"
    # Actually 'ü' becomes 'u' + combining diaeresis
    s = unicodedata.normalize('NFKD', s)
    # Output: 'München' (where 'ü' is 'u' + combining diaeresis character)
    s = s.encode('ascii', 'ignore').decode('ascii')
    # Output: 'Munchen'  (the accent dropped)
    if remove_chars is None:
        remove_chars = ['"', "'", "[", "]", "/", "\\"]
    for c in remove_chars:
        s = s.replace(c, "")
    return s if s else None


def clean_name(name):
    name = clean_string(name)
    if name and ("name" in name.lower() or "company name" in name.lower()):
        return None
    return name


def convert_int(val):
    try:
        if pd.isna(val) or val == "":
            return None
        return int(float(val))
    except:
        return None


def row_to_text(row):
    parts = [
        row.get("name", ""),
        row.get("industry", ""),
        row.get("locality", ""),
        row.get("country", "")
    ]
    return " ".join([p for p in parts if p])

def split_locality(locality: str, country: Optional[str] = None) -> Tuple[Optional[str], Optional[str]]:
    """
    Splits a 'locality' field of form 'city, state, country' (or shorter) into city and state.
    Handles missing parts gracefully.
    Returns (city, state)
    """
    if not locality or pd.isna(locality):
        return None, None

    parts = [p.strip() for p in str(locality).split(",") if p.strip()]
    n = len(parts)

    if n == 3:
        city, state, _country = parts
    elif n == 2:
        city, state = parts
    elif n == 1:
        city, state = parts[0], None
    else:
        city, state = None, None

    # if a country field exists and locality ends with same, ignore duplication
    if country:
        c_low = str(country).strip().lower()
        if city and city.strip().lower() == c_low:
            city = None
        if state and state.strip().lower() == c_low:
            state = None

    return city, state

# ===== checkpoint helpers =====
def _get_csv_mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except Exception:
        return 0.0


def _read_checkpoint_payload() -> dict:
    try:
        with open(CHECKPOINT_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            return data
    except FileNotFoundError:
        return {}
    except Exception:
        return {}
    return {}


def load_checkpoint(csv_path: str, index_name: str) -> int:
    """
    Return the durable row offset (number of CSV rows fully processed) if the
    checkpoint file exists and matches the current CSV file and index. Otherwise 0.
    """
    try:
        data = _read_checkpoint_payload()
        if not data:
            return 0
        if data.get("csv_file") != csv_path:
            return 0
        if data.get("index") != index_name:
            return 0
        # Basic validation that CSV did not change since checkpoint
        if float(data.get("csv_mtime", 0)) != _get_csv_mtime(csv_path):
            return 0
        offset = int(data.get("row_offset", 0))
        return max(0, offset)
    except FileNotFoundError:
        return 0
    except Exception:
        return 0


def save_checkpoint(csv_path: str, index_name: str, row_offset: int, *, total_indexed: int | None = None, total_failed: int | None = None) -> None:
    payload = {
        "csv_file": csv_path,
        "index": index_name,
        "row_offset": int(row_offset),
        "csv_mtime": _get_csv_mtime(csv_path),
        "updated_at": int(time.time()),
    }
    # Optionally persist simple metrics
    if total_indexed is not None:
        payload["total_indexed"] = int(total_indexed)
    if total_failed is not None:
        payload["total_failed"] = int(total_failed)
    try:
        os.makedirs(os.path.dirname(CHECKPOINT_FILE), exist_ok=True)
    except Exception:
        pass
    # Atomic write: write temp file then replace
    tmp_path = f"{CHECKPOINT_FILE}.tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        os.replace(tmp_path, CHECKPOINT_FILE)
    except Exception as e:
        print("Warning: failed to write checkpoint:", e)

# Wait for ES to be available
def wait_for_es(timeout_s=300, interval=5):
    start = time.time()
    while time.time() - start < timeout_s:
        try:
            if es.ping():
                print("Elasticsearch reachable at", ES_URL)
                return True
        except Exception:
            pass
        print("Waiting for Elasticsearch...", end="\r")
        time.sleep(interval)
    raise SystemExit("Elasticsearch not reachable after waiting")

# Robust embedding call with retries + exponential backoff
def embed_batch_with_retry(texts: List[str]) -> List[List[float]]:
    attempt = 0
    while attempt <= MAX_RETRIES:
        try:
            resp = client.embeddings.create(model=MODEL, input=texts)
            return [d.embedding for d in resp.data]
        except Exception as e:
            attempt += 1
            wait = BACKOFF_BASE ** attempt
            print(f"[embed error] attempt {attempt}/{MAX_RETRIES}: {e}. backing off {wait:.1f}s")
            time.sleep(wait)
    raise RuntimeError(f"Failed to embed batch after {MAX_RETRIES} retries")

# Worker callable for threadpool: takes a list of (doc_id, doc, text) and returns list of docs to index
def worker_prepare(actions_batch: List[Tuple[str, dict, str]]) -> List[Tuple[str, dict]]:
    texts = [t for (_id, doc, t) in actions_batch]
    embeddings = embed_batch_with_retry(texts)
    prepared = []
    for (doc_id, doc, txt), vec in zip(actions_batch, embeddings):
        doc["embed_text"] = txt
        doc["vector_embedding"] = vec
        prepared.append((doc_id, doc))
    return prepared

# streaming_bulk wrapper that logs per-item failures and writes dead-letter using an in-memory map
def bulk_index_streaming(prepared_docs: Iterable[Tuple[str, dict]], chunk_size: int = 500) -> Tuple[int, int]:
    """
    prepared_docs: iterable of (doc_id, doc)

    This implementation builds an in-memory map of doc_id -> doc for the current prepared_docs iterator
    (only for the number of docs in the iterator). When streaming_bulk returns an error for an item, we
    can look up and write the original doc to DEAD_LETTER.
    """

    # Materialize prepared_docs into a list (it's safe because these are per-batch / per-worker sized)
    batch = list(prepared_docs)
    id_to_doc = {doc_id: doc for doc_id, doc in batch}

    def actions():
        for doc_id, doc in batch:
            yield {
                "_op_type": "index",
                "_index": INDEX,
                "_id": doc_id,
                "_source": doc
            }

    failed_count = 0
    total = 0

    for ok, item in streaming_bulk(client=es, actions=actions(), chunk_size=chunk_size, raise_on_error=False):
        total += 1
        if not ok:
            failed_count += 1
            # item example: {'index': {'_id': '123', 'status': 400, 'error': {...}}}
            try:
                # write raw ES error metadata to FAILED_LOG
                with open(FAILED_LOG, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(item) + "\n")

                # extract id and write original doc to DEAD_LETTER for reprocessing
                es_meta = next(iter(item.values()))
                doc_id = es_meta.get("_id")
                orig = id_to_doc.get(doc_id)
                if orig is not None:
                    with open(DEAD_LETTER, "a", encoding="utf-8") as dfh:
                        # store as JSONL: {"_id": id, "doc": {...}, "error": {...}}
                        record = {"_id": doc_id, "doc": orig, "error": es_meta.get("error")}
                        dfh.write(json.dumps(record) + "\n")
                else:
                    # fallback: write the ES meta so we can at least know which id failed
                    with open(FAILED_LOG, "a", encoding="utf-8") as fh:
                        fh.write(f"Missing original for id={doc_id} in memory map\n")
            except Exception as e:
                print("Error while logging failed item:", e)
    return total, failed_count

# ===== preflight OpenAI speed check =====
print("\n===== OpenAI Embedding Pre-flight =====")
sample_texts = ["OpenAI embedding test"] * 5
try:
    start = time.time()
    resp = client.embeddings.create(model=MODEL, input=sample_texts)
    elapsed = time.time() - start
    dims = len(resp.data[0].embedding)
    avg_per_embedding = elapsed / len(sample_texts)
    print(f"Embedding dimensions: {dims}")
    print(f"Time for batch: {elapsed:.2f}s")
    print(f"Average time per embedding: {avg_per_embedding:.2f}s")
    print(f"Approx embeddings per minute: {int(60/avg_per_embedding)}")
    print(f"Approx embeddings per hour: {int(3600/avg_per_embedding)}")
    print(f"Max tokens per input (approx): 8192")
except Exception as e:
    print("OpenAI connectivity / throughput test failed:", e)
    raise

# ===== Estimation =====
print("\n===== Estimating tokens and runtime =====")
sample_rows = pd.read_csv(CSV_FILE, nrows=500)
sample_texts_est = [row_to_text({
    "name": clean_name(r.get("name")),
    "industry": clean_string(r.get("industry")),
    "locality": clean_string(r.get("locality")),
    "country": clean_string(r.get("country"))
}) for _, r in sample_rows.iterrows()]

avg_chars = sum(len(t) for t in sample_texts_est) / len(sample_texts_est)
avg_tokens_per_row = max(1, int(avg_chars / 4))
total_rows_est = sum(1 for _ in open(CSV_FILE)) - 1
total_tokens_est = total_rows_est * avg_tokens_per_row
estimated_minutes = total_rows_est * avg_per_embedding / 60
estimated_hours = estimated_minutes / 60

print(f"Estimated average tokens per row: {avg_tokens_per_row}")
print(f"Estimated total tokens: {total_tokens_est}")
print(f"Estimated time to process {total_rows_est} rows (single-worker estimate): ~{estimated_minutes:.1f} min (~{estimated_hours:.2f} h)")
print(f"Embeddings per batch ({BATCH_SIZE} rows), workers: {MAX_WORKERS}")

# ===== MAIN ingestion loop with parallel embedding and streaming_bulk indexing =====
def main():
    wait_for_es()

    # Determine starting point from checkpoint
    committed_rows = load_checkpoint(CSV_FILE, INDEX)
    # Initialize totals from checkpoint if available
    _existing = _read_checkpoint_payload()
    total_indexed = int(_existing.get("total_indexed", 0)) if _existing else 0
    total_failed = int(_existing.get("total_failed", 0)) if _existing else 0
    if committed_rows > 0:
        print(f"Resuming from checkpoint at row {committed_rows}")
    else:
        print("No checkpoint found. Starting from beginning.")

    # iterate CSV in BATCH_SIZE chunks (these are embed batches), skipping rows already committed
    # Keep header (line 0) and skip data rows [1..committed_rows]
    skip = range(1, committed_rows + 1) if committed_rows > 0 else None
    df_iter = pd.read_csv(CSV_FILE, chunksize=BATCH_SIZE, skiprows=skip)
    total_rows = total_rows_est

    interrupted = {"flag": False}

    def _on_signal(signum, frame):
        interrupted["flag"] = True
        print(f"\nReceived signal {signum}. Stopping gracefully...")

    try:
        signal.signal(signal.SIGINT, _on_signal)
        signal.signal(signal.SIGTERM, _on_signal)
    except Exception:
        # Signals may not be available on some platforms (e.g., Windows threads); ignore
        pass

    total_embedded = 0
    total_index_attempted = 0
    run_indexed_ok = 0
    run_failed = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = []  # queue of tuples (future, batch_row_count)
        pbar = tqdm(total=total_rows, initial=committed_rows, desc="Processing rows", unit="rows", mininterval=1.0)
        # ===== Initialize a global row counter =====
        row_counter = committed_rows  # start from checkpoint
        for chunk in df_iter:
            if interrupted["flag"]:
                break
            actions_batch = []
            batch_included_rows = 0  # rows that will be indexed in this batch
            for _, r in chunk.iterrows():
                if interrupted["flag"]:
                    break
                doc_id = str(r.get("id"))
                # Build original_msg (CSV-formatted representation of the raw parsed row values)
                # Convert NaN -> empty string to avoid "nan" text, keep original cell text otherwise
                row_values = []
                for v in r.tolist():
                    if pd.isna(v):
                        row_values.append("")
                    else:
                        # keep original string representation (don't run clean_string here)
                        row_values.append(str(v))
                
                buf = io.StringIO()
                csv.writer(buf, quoting=csv.QUOTE_MINIMAL, lineterminator='').writerow(row_values)
                original_msg = buf.getvalue()
                buf.close()
                clean_doc = {
                    "id": doc_id,
                    "original_msg": original_msg, 
                    "name": clean_name(r.get("name")),
                    "domain": clean_string(r.get("domain")),
                    "year_founded": convert_int(r.get("year founded")),
                    "industry": clean_string(r.get("industry")),
                    "size_range": clean_string(r.get("size range")),
                    "locality": clean_string(r.get("locality")),
                    "country": clean_string(r.get("country")),
                    "linkedin_url": clean_string(r.get("linkedin url"), remove_chars=['"', "'", "[", "]", "\\"]),  # in url want to keep "/"
                    "current_employee_estimate": convert_int(r.get("current employee estimate")),
                    "total_employee_estimate": convert_int(r.get("total employee estimate"))
                }
                
                city, state = split_locality(clean_doc.get("locality"), clean_doc.get("country"))
                clean_doc["city"] = city
                clean_doc["state"] = state
            

                # Inside your CSV iteration loop, after creating clean_doc:
                row_counter += 1  # increment for each row

                # Initialize shared_tags as None
                clean_doc["shared_tags"] = None

                # Assign based on row ranges
                if row_counter <= 100:
                    clean_doc["shared_tags"] = "shared tag 1"
                elif 201 <= row_counter <= 300:
                    clean_doc["shared_tags"] = "shared tag 2"
                elif 301 <= row_counter <= 400:
                    clean_doc["shared_tags"] = "shared tag 3"

                search_text = row_to_text(clean_doc)
                if not any([clean_doc.get("name"), clean_doc.get("industry"), clean_doc.get("locality"), clean_doc.get("country")]):
                    # This row is considered processed (no index action needed)
                    committed_rows += 1
                    pbar.update(1)
                    # Save checkpoint periodically
                    if committed_rows % CHECKPOINT_INTERVAL == 0:
                        save_checkpoint(CSV_FILE, INDEX, committed_rows)
                    continue

                actions_batch.append((doc_id, clean_doc, search_text))
            batch_included_rows = len(actions_batch)

            if not actions_batch:
                # Nothing to do for this chunk
                if interrupted["flag"]:
                    break
                continue

            # If we're interrupted mid-chunk, synchronously flush this partial batch now
            if interrupted["flag"]:
                try:
                    prepared = worker_prepare(actions_batch)
                    total_embedded += len(prepared)
                    _total, _failed = bulk_index_streaming(prepared)
                    total_index_attempted += _total
                    total_indexed += max(0, _total - _failed)
                    committed_rows += batch_included_rows
                    pbar.update(batch_included_rows)
                    if committed_rows % CHECKPOINT_INTERVAL == 0:
                        save_checkpoint(CSV_FILE, INDEX, committed_rows, total_indexed=total_indexed, total_failed=total_failed)
                except Exception as e:
                    print("Error flushing partial batch on interrupt:", e)
                # break outer loop to move to draining futures
                break

            # Submit this embed batch to worker which will return prepared docs (doc_id, doc)
            future = executor.submit(worker_prepare, actions_batch)
            futures.append((future, batch_included_rows))

            # If we have too many futures in flight, wait for first to complete and index it
            while len(futures) > 2 * MAX_WORKERS:
                f, row_count = futures.pop(0)
                try:
                    prepared = f.result()
                    # Accounting: embedding done for this batch
                    total_embedded += len(prepared)
                    # prepared is a list of (doc_id, doc) for this sub-batch; stream it and log failures to dead-letter
                    _total, _failed = bulk_index_streaming(prepared)
                    total_index_attempted += _total
                    inc_ok = max(0, _total - _failed)
                    total_indexed += inc_ok
                    total_failed += _failed
                    run_indexed_ok += inc_ok
                    run_failed += _failed
                    # Commit exactly the number of rows included in this batch
                    committed_rows += row_count
                    pbar.update(row_count)
                    if committed_rows % CHECKPOINT_INTERVAL == 0:
                        save_checkpoint(CSV_FILE, INDEX, committed_rows, total_indexed=total_indexed, total_failed=total_failed)
                except Exception as e:
                    print("Error in worker or indexing:", e)

        # flush remaining futures
        for f, row_count in [(ft, rc) for (ft, rc) in futures]:
            try:
                prepared = f.result()
                total_embedded += len(prepared)
                _total, _failed = bulk_index_streaming(prepared)
                total_index_attempted += _total
                inc_ok = max(0, _total - _failed)
                total_indexed += inc_ok
                total_failed += _failed
                run_indexed_ok += inc_ok
                run_failed += _failed
                committed_rows += row_count
                pbar.update(row_count)
                if committed_rows % CHECKPOINT_INTERVAL == 0:
                    save_checkpoint(CSV_FILE, INDEX, committed_rows, total_indexed=total_indexed, total_failed=total_failed)
            except Exception as e:
                print("Final-stage worker/indexing error:", e)

        pbar.close()
        # Final checkpoint at the end
        save_checkpoint(CSV_FILE, INDEX, committed_rows, total_indexed=total_indexed, total_failed=total_failed)

    # Final summary (per-run and cumulative)
    print(f"\nRun summary:")
    print(f"  Embedded rows: {total_embedded}")
    print(f"  Index attempted: {total_index_attempted}")
    print(f"  Indexed OK (this run): {run_indexed_ok}")
    print(f"  Failed (this run): {run_failed}")
    print("Cumulative summary:")
    print(f"  Indexed OK (all runs): {total_indexed}")
    print(f"  Failed (all runs): {total_failed}")

if __name__ == "__main__":
    start_all = time.time()
    main()
    print("All done! Elapsed:", time.time() - start_all)
