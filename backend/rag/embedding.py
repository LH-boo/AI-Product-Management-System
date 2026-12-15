"""本地语义模型，未提供权重时保留哈希向量用于开发测试。"""
import hashlib
import math
from typing import List
from config import settings
from rag.local_models import encode

FALLBACK_DIM = 256


def is_placeholder_key(key: str) -> bool:
    """判断 API Key 是否为空或占位符（如包含 xxxx）"""
    text = (key or "").strip()
    if not text:
        return True
    return "xxxx" in text.lower()


def has_embedding_key():
    return False


def _tokens(text: str) -> List[str]:
    """粗粒度分词：单字符 + 相邻字符二元组（对中文友好）"""
    content = (text or "").lower()
    chars = [ch for ch in content if not ch.isspace()]
    tokens = list(chars)
    tokens.extend(chars[i] + chars[i + 1] for i in range(len(chars) - 1))
    return tokens


def _local_embedding(text: str, dim: int = FALLBACK_DIM) -> List[float]:
    """本地兜底向量：基于哈希词袋 + L2 归一化"""
    vector = [0.0] * dim
    for token in _tokens(text):
        digest = hashlib.md5(token.encode("utf-8")).hexdigest()
        index = int(digest, 16) % dim
        vector[index] += 1.0
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


def embed_texts(texts: List[str]) -> List[List[float]]:
    """本地批量向量化，模型错误直接抛出"""
    contents = list(texts or [])
    if not contents:
        return []
    if settings.DENSE_MODEL_PATH:
        return encode(contents)
    return [_local_embedding(content) for content in contents]


def embed_query(text: str) -> List[float]:
    """单条文本向量化（检索用）"""
    vectors = embed_texts([text])
    return vectors[0] if vectors else _local_embedding(text)
