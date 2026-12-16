"""Local Chroma + Elasticsearch retrieval with weighted reciprocal rank fusion."""
import hashlib
import json
import math
import re
from functools import lru_cache

import httpx

from config import settings


def identity(row):
    return hashlib.sha256(f"{row['source']}\0{row['chunk_index']}".encode()).hexdigest()


def weights(text, dense, sparse):
    if not dense:
        return 0., 1.
    if not sparse:
        return 1., 0.
    # Exact identifiers benefit from lexical retrieval. Longer questions favor semantics.
    if re.search(r"[a-zA-Z]+[-_]*\d+|\d{4,}|[“\"].+?[”\"]", text):
        return .25, .75
    if len(text) <= 6:
        return .4, .6
    if len(text) >= 16 or re.search("如何|为什么|怎么办|能否|怎么", text):
        return .7, .3
    return .55, .45


def fuse(text, dense, sparse, k=60, *, fixed=False):
    if k < 1:
        raise ValueError("RRF_K 必须大于 0")
    merged = {}
    wd, ws = (.5, .5) if fixed else weights(text, dense, sparse)
    for channel, hits, weight in (("dense", dense, wd), ("bm25", sparse, ws)):
        for rank, hit in enumerate(hits, 1):
            key = identity(hit)
            row = merged.setdefault(key, {**hit, "rrf": 0., "weights": {"dense": wd, "bm25": ws}})
            if channel + "_rank" in row or row["content"] != hit["content"]:
                continue
            row[channel + "_rank"] = rank
            row["rrf"] += weight / (k + rank)
    return sorted(merged.values(), key=lambda r: -r["rrf"])


@lru_cache(maxsize=1)
def client():
    url = httpx.URL(settings.ES_URL)
    if url.host not in ("localhost", "127.0.0.1", "::1") or url.scheme not in ("http", "https"):
        raise ValueError("ES_URL 必须指向本机")
    if not re.fullmatch("[a-z][a-z0-9_-]{1,127}", settings.ES_INDEX):
        raise ValueError("ES_INDEX 必须是独立的索引名称")
    return httpx.Client(base_url=str(url).rstrip("/") + "/" + settings.ES_INDEX + "/",
                        auth=(settings.ES_USER, settings.ES_PASSWORD) if settings.ES_USER else None,
                        verify=settings.ES_CA or True, trust_env=False, timeout=60)


def ensure_index():
    es = client()
    response = es.head("")
    if response.status_code == 404:
        es.put("", json={"mappings": {"properties": {
            "source": {"type": "keyword"}, "category": {"type": "keyword"},
            "chunk_index": {"type": "integer"}, "content": {"type": "text", "analyzer": "standard"},
            "generation": {"type": "keyword"}
        }}}).raise_for_status()
    else:
        response.raise_for_status()


def sync(chunks, source=None):
    import uuid
    es = client()
    generation = uuid.uuid4().hex
    for start in range(0, len(chunks), 128):
        lines = []
        for item in chunks[start:start+128]:
            lines.extend([json.dumps({"index": {"_id": identity(item)}}),
                          json.dumps(dict(item, generation=generation), ensure_ascii=False)])
        data = es.post("_bulk", content=("\n".join(lines)+"\n").encode(),
                       headers={"Content-Type": "application/x-ndjson"}).raise_for_status().json()
        if data["errors"]:
            raise RuntimeError("ES 部分文档写入失败，请检查映射并重建")
    es.post("_refresh").raise_for_status()
    filters = [{"exists": {"field": "generation"}}]
    if source:
        filters.append({"term": {"source": source}})
    result = es.post("_delete_by_query?refresh=true", json={"query": {"bool": {
        "filter": filters, "must_not": [{"term": {"generation": generation}}]
    }}}).raise_for_status().json()
    if result.get("failures") or result.get("timed_out"):
        raise RuntimeError("清理 ES 旧分块失败")


def lexical(text, limit):
    response = client().post("_search", json={"size": limit,
        "_source": ["source", "category", "chunk_index", "content", "page", "ocr"],
        "query": {"match": {"content": text}}})
    if response.status_code == 404:
        return []
    return [h["_source"] for h in response.raise_for_status().json()["hits"]["hits"]]


def rerank(text, rows, limit):
    if not rows:
        return []
    from rag.local_models import predict
    candidates = rows[:max(limit, settings.RERANK_POOL)]
    scores = predict(text, [r["content"] for r in candidates])
    if len(scores) != len(candidates) or not all(math.isfinite(x) for x in scores):
        raise ValueError("重排模型返回的分数无效")
    ranked = [dict(row, score=float(score)) for row, score in zip(candidates, scores)]
    return sorted(ranked, key=lambda r: -r["score"])[:limit]


def search(text, limit):
    from rag import vector_store
    from rag.embedding import embed_query
    size = max(settings.RECALL_K, settings.RERANK_POOL, limit)
    dense = vector_store.query(embed_query(text), size) if vector_store.count() else []
    sparse = lexical(text, size)
    return rerank(text, fuse(text, dense, sparse, settings.RRF_K), limit)
