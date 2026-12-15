"""
全局配置
所有可调参数集中在这里，通过 .env 文件注入，代码里不要写死。
"""
import os
from pathlib import Path

from dotenv import load_dotenv

# 项目根目录：backend/ 的上一级
BASE_DIR = Path(__file__).resolve().parent.parent

# 加载根目录下的 .env
load_dotenv(BASE_DIR / ".env")


def _get(key: str, default: str = "") -> str:
    return os.getenv(key, default)


def _get_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except (TypeError, ValueError):
        return default


def _get_bool(key: str, default: bool = False) -> bool:
    return str(os.getenv(key, str(default))).lower() in ("1", "true", "yes", "on")


class Settings:
    # ---------- 应用 ----------
    APP_NAME: str = _get("APP_NAME", "AI智能商品管理系统")
    APP_HOST: str = _get("APP_HOST", "0.0.0.0")
    APP_PORT: int = _get_int("APP_PORT", 8000)
    DEBUG: bool = _get_bool("DEBUG", True)

    # ---------- MySQL ----------
    MYSQL_HOST: str = _get("MYSQL_HOST", "127.0.0.1")
    MYSQL_PORT: int = _get_int("MYSQL_PORT", 3306)
    MYSQL_USER: str = _get("MYSQL_USER", "root")
    MYSQL_PASSWORD: str = _get("MYSQL_PASSWORD", "123456")
    MYSQL_DB: str = _get("MYSQL_DB", "ai_product")

    @property
    def DB_URL(self) -> str:
        return (
            f"mysql+pymysql://{self.MYSQL_USER}:{self.MYSQL_PASSWORD}"
            f"@{self.MYSQL_HOST}:{self.MYSQL_PORT}/{self.MYSQL_DB}?charset=utf8mb4"
        )

    INTENT_VERSION = _get("INTENT_VERSION", "")
    LLM_VERSION = _get("LLM_VERSION", "")
    INTENT_MODEL_PATH = _get("INTENT_MODEL_PATH")
    INTENT_ADAPTER = _get("INTENT_ADAPTER")
    INTENT_DEVICE = _get("INTENT_DEVICE", "cpu")
    INTENT_MAX_LENGTH = _get_int("INTENT_MAX_LENGTH", 256)
    INTENT_THRESHOLD = float(_get("INTENT_THRESHOLD", "0.65"))
    INTENT_LABEL_MAP = _get("INTENT_LABEL_MAP", "{}")
    INTENT_BASE_URL = _get("INTENT_BASE_URL")
    INTENT_MODEL = _get("INTENT_MODEL", "intent")
    INTENT_PROMPT = _get("INTENT_PROMPT", (
        "只输出一个意图标签。商品 product，库存 inventory，订单 order，销售分析 analytics，"
        "跨领域查询 agent，制度和售后文档 knowledge，普通交流 chat，不明确 unknown。"
    ))

    # ---------- LLM ----------
    LLM_BASE_URL: str = _get("LLM_BASE_URL", "http://127.0.0.1:8001/v1")
    LLM_API_KEY: str = _get("LLM_API_KEY", "")
    LLM_MODEL: str = _get("LLM_MODEL", "qwen8b")
    LLM_TEMPERATURE: float = float(_get("LLM_TEMPERATURE", "0.3"))

    # ---------- Embedding ----------
    EMBEDDING_BASE_URL: str = _get("EMBEDDING_BASE_URL", "http://127.0.0.1:8001/v1")
    EMBEDDING_API_KEY: str = _get("EMBEDDING_API_KEY", "")
    EMBEDDING_MODEL: str = _get("EMBEDDING_MODEL", "text-embedding-3-small")

    # ---------- RAG ----------
    ES_URL = _get("ES_URL", "http://127.0.0.1:9200")
    ES_INDEX = _get("ES_INDEX", "hengxu_knowledge_v1")
    ES_USER = _get("ES_USER")
    ES_PASSWORD = _get("ES_PASSWORD")
    ES_CA = _get("ES_CA")
    RRF_K = _get_int("RRF_K", 60)
    RECALL_K = _get_int("RECALL_K", 30)
    RERANK_POOL = _get_int("RERANK_POOL", 20)
    DENSE_MODEL_PATH = _get("DENSE_MODEL_PATH")
    RERANKER_PATH = _get("RERANKER_PATH")
    RAG_DEVICE = _get("RAG_DEVICE", "cpu")
    CHROMA_DIR: str = str(BASE_DIR / _get("CHROMA_DIR", "chroma_db"))
    CHROMA_COLLECTION: str = _get("CHROMA_COLLECTION", "product_knowledge_hybrid_v1")
    TOP_K: int = _get_int("TOP_K", 4)
    CHUNK_SIZE: int = _get_int("CHUNK_SIZE", 500)
    CHUNK_OVERLAP: int = _get_int("CHUNK_OVERLAP", 80)

    # ---------- 目录 ----------
    BASE_DIR: Path = BASE_DIR
    KNOWLEDGE_DIR: Path = BASE_DIR / "backend" / "knowledge"
    FRONTEND_DIR: Path = BASE_DIR / "frontend"


settings = Settings()

