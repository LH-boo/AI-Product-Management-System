"""Compare five rankings on the same labeled document queries."""
from math import log2

from pydantic import BaseModel, Field, StringConstraints
from typing import Annotated
from config import settings
from rag import hybrid, vector_store
from rag.embedding import embed_query
from rag.rag_search import index_lock

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)]


class Example(BaseModel):
    question: Text
    sources: list[Text] = Field(min_length=1, max_length=20)


class Batch(BaseModel):
    examples: list[Example] = Field(min_length=1, max_length=30)
    k: int = Field(default=4, ge=1, le=20)


def metrics(rows, expected, k):
    docs = list(dict.fromkeys(row["source"] for row in rows))[:k]
    gold = set(expected)
    ranks = [i for i, doc in enumerate(docs, 1) if doc in gold]
    ideal = sum(1/log2(i+1) for i in range(1, min(k, len(gold))+1))
    return {"recall": len(ranks)/len(gold), "mrr": 1/ranks[0] if ranks else 0.,
            "ndcg": sum(1/log2(i+1) for i in ranks)/ideal, "documents": docs}


def evaluate(batch):
    k = batch.k
    results = []
    for case in batch.examples:
        with index_lock:
            if not vector_store.count():
                raise ValueError("请先建立向量索引")
            size = max(k, settings.RECALL_K, settings.RERANK_POOL)
            dense = vector_store.query(embed_query(case.question), size)
            sparse = hybrid.lexical(case.question, size)
            if not dense:
                raise ValueError("向量查询未返回结果，请检查向量模型和索引")
        fixed = hybrid.fuse(case.question, dense, sparse, settings.RRF_K, fixed=True)
        dynamic = hybrid.fuse(case.question, dense, sparse, settings.RRF_K)
        ranked = hybrid.rerank(case.question, dynamic, max(k, settings.RERANK_POOL))
        methods = {"Chroma": dense, "BM25": sparse, "等权 RRF": fixed,
                   "动态 RRF": dynamic, "动态 RRF + 重排": ranked}
        results.append({"question": case.question, "sources": case.sources,
                        "scores": {n: metrics(rows, case.sources, k) for n, rows in methods.items()}})
    summary = {name: {key: sum(r["scores"][name][key] for r in results)/len(results)
                       for key in ("recall", "mrr", "ndcg")} for name in results[0]["scores"]}
    return {"summary": summary, "details": results, "k": k,
            "encoder": "本地语义模型" if settings.DENSE_MODEL_PATH else "开发用哈希向量"}
