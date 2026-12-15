"""单标签分类器或本机生成式意图服务。只接受预定义路由。"""
import json
import math
from functools import lru_cache
from pathlib import Path
from threading import Lock

from config import settings
from services.telemetry import measured

GROUPS = {
    "product": ("search_product", "search_product_by_category", "get_product_detail"),
    "inventory": ("search_inventory", "get_low_stock_products"),
    "order": ("search_order", "get_order_statistics"),
    "analytics": ("get_sales_statistics", "get_top_products"),
}
ROUTES = {**dict.fromkeys(GROUPS, "agent"), "agent": "agent",
          "knowledge": "rag", "chat": "chat", "unknown": "clarify"}
_lock = Lock()


def enabled():
    return bool(settings.INTENT_MODEL_PATH or settings.INTENT_BASE_URL)


def resolve(label, confidence=None, index=None):
    mapping = json.loads(settings.INTENT_LABEL_MAP)
    if not isinstance(mapping, dict):
        raise ValueError("INTENT_LABEL_MAP 必须是 JSON 对象")
    target = mapping.get(label, label)
    if index is not None:
        target = mapping.get(str(index), target)
    if confidence is not None:
        if not math.isfinite(confidence) or not 0 <= confidence <= 1:
            raise ValueError("分类器分数异常")
        if confidence < settings.INTENT_THRESHOLD:
            target = "unknown"
    if target not in ROUTES:
        target = "unknown"
    return {"label": target, "route": ROUTES[target], "confidence": confidence}


@lru_cache(maxsize=1)
def _load(path, adapter, device):
    from transformers import AutoTokenizer, AutoModelForSequenceClassification

    if not Path(path).is_dir():
        raise ValueError("找不到本地意图权重目录")
    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
    model, info = AutoModelForSequenceClassification.from_pretrained(
        path, local_files_only=True, output_loading_info=True
    )
    if not adapter and info["missing_keys"]:
        raise ValueError("分类权重不完整，请检查分类头与基座是否匹配")
    if adapter:
        from peft import PeftModel
        if not Path(adapter).is_dir():
            raise ValueError("找不到本地意图 LoRA 目录")
        model = PeftModel.from_pretrained(model, adapter, local_files_only=True)
    return tokenizer, model.to(device).eval()


def _classify(text):
    import torch

    with _lock, torch.inference_mode():
        tokenizer, model = _load(settings.INTENT_MODEL_PATH, settings.INTENT_ADAPTER,
                                 settings.INTENT_DEVICE)
        inputs = tokenizer(text, return_tensors="pt", truncation=True,
                           max_length=settings.INTENT_MAX_LENGTH).to(settings.INTENT_DEVICE)
        logits = model(**inputs).logits[0].float()
        if logits.ndim != 1 or logits.numel() < 2:
            raise ValueError("意图权重需要多类别单标签分类头")
        score, index = logits.softmax(dim=-1).max(dim=-1)
        i = index.item()
        return resolve(model.config.id2label[i], score.item(), i)


def _generate(text):
    from utils.llm import local_client

    response = local_client(settings.INTENT_BASE_URL).chat.completions.create(
        model=settings.INTENT_MODEL, temperature=0, max_tokens=64,
        messages=[{"role": "system", "content": settings.INTENT_PROMPT},
                  {"role": "user", "content": text}],
    )
    value = (response.choices[0].message.content or "").strip()
    if value.startswith("{"):
        value = json.loads(value).get("intent")
    return resolve(value if isinstance(value, str) else "unknown")


@measured("intent")
def predict(text):
    if not enabled():
        raise ValueError("请配置 INTENT_MODEL_PATH 或 INTENT_BASE_URL")
    if settings.INTENT_MODEL_PATH and settings.INTENT_BASE_URL:
        raise ValueError("只能启用一种意图模型")
    if not 0 <= settings.INTENT_THRESHOLD <= 1:
        raise ValueError("INTENT_THRESHOLD 应在 0 到 1 之间")
    return _classify(text) if settings.INTENT_MODEL_PATH else _generate(text)
