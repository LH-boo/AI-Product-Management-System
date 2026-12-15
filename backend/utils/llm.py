"""本机推理客户端。未启用意图模型时兼容原有 API 配置。"""
from functools import lru_cache
from urllib.parse import urlsplit
import httpx
from services.intent import enabled
from typing import List, Optional

from openai import OpenAI

from config import settings

_llm_client: Optional[OpenAI] = None
_embedding_client: Optional[OpenAI] = None


@lru_cache(maxsize=2)
def local_client(url: str) -> OpenAI:
    parsed = urlsplit(url)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "::1"):
        raise ValueError("双模型模式仅允许 HTTP 回环地址")
    return OpenAI(base_url=url, api_key="local", max_retries=0,
                  http_client=httpx.Client(trust_env=False, follow_redirects=False, timeout=120))


def get_llm_client() -> OpenAI:
    global _llm_client
    if enabled():
        return local_client(settings.LLM_BASE_URL)
    if _llm_client is None:
        _llm_client = OpenAI(base_url=settings.LLM_BASE_URL, api_key=settings.LLM_API_KEY)
    return _llm_client


def get_embedding_client() -> OpenAI:
    global _embedding_client
    if _embedding_client is None:
        _embedding_client = OpenAI(
            base_url=settings.EMBEDDING_BASE_URL, api_key=settings.EMBEDDING_API_KEY
        )
    return _embedding_client


from services.telemetry import measured


@measured("answer")
def completion(**kwargs):
    return get_llm_client().chat.completions.create(**kwargs)


def chat(
    messages: List[dict],
    temperature: Optional[float] = None,
    model: Optional[str] = None,
) -> str:
    """调用大模型，返回纯文本答案"""
    resp = completion(
        model=model or settings.LLM_MODEL,
        messages=messages,
        temperature=settings.LLM_TEMPERATURE if temperature is None else temperature,
    )
    return (resp.choices[0].message.content or "").strip()


def embed(texts: List[str]) -> List[List[float]]:
    """文本向量化，返回向量列表"""
    resp = get_embedding_client().embeddings.create(
        model=settings.EMBEDDING_MODEL, input=texts
    )
    return [item.embedding for item in resp.data]
