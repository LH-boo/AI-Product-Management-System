"""AI 中心接口 /api/ai（问答 / Agent 调用链 / 会话历史）"""
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from api.auth_api import account_db
from services import ai_service, intent
from utils.response import fail, ok

router = APIRouter(prefix="/api/ai", tags=["AI助手"])


class ChatIn(BaseModel):
    """普通问答入参"""
    question: str
    session_id: str = Field("default", max_length=50)


@router.get("/models")
def model_status():
    """返回运行统计，仅读取内存，不触发模型加载。"""
    from config import settings
    from services.telemetry import snapshot

    local = intent.enabled()
    return ok({"models": [
        dict(snapshot("intent"), name=settings.INTENT_MODEL,
             mode=("分类模型 · " + settings.INTENT_DEVICE if settings.INTENT_MODEL_PATH
                   else "本机生成服务" if local else "未配置"),
             version=settings.INTENT_VERSION),
        dict(snapshot("answer"), name=settings.LLM_MODEL,
             mode="本机推理服务" if local else "兼容模式", version=settings.LLM_VERSION)
    ], "top_k": settings.TOP_K, "chunk_size": settings.CHUNK_SIZE,
        "threshold": settings.INTENT_THRESHOLD if settings.INTENT_MODEL_PATH else None})


@router.post("/models/check")
def check_models():
    """手动发起两次固定短输入推理，分别验证两个模型。"""
    from utils.llm import completion
    from config import settings

    if not intent.enabled():
        return fail("请先配置本地意图模型")
    checks = [
        lambda: intent.predict("库存预警"),
        lambda: completion(model=settings.LLM_MODEL, max_tokens=8,
                           messages=[{"role": "user", "content": "回复 OK"}]),
    ]
    for check in checks:
        try:
            check()
        except Exception:
            # measured 分别记录失败，仍需检查下一个模型。
            continue
    return model_status()


@router.post("/intent")
def classify(payload: ChatIn):
    """仅测试意图模型，不查库或调用回答模型。"""
    if not payload.question.strip():
        return fail("问题不能为空")
    try:
        return ok(intent.predict(payload.question.strip()))
    except Exception as exc:
        return fail(f"意图识别失败：{exc}")


@router.post("/chat")
def chat(payload: ChatIn, db: Session = Depends(account_db)):
    """自动问答，配置意图模型后按意图分流"""
    if not payload.question or not payload.question.strip():
        return fail("问题不能为空")
    try:
        data = ai_service.chat_with_ai(payload.question, payload.session_id, db)
    except Exception as exc:
        return fail(f"AI 问答失败：{exc}")
    return ok(data)


@router.get("/trace")
def trace(limit: int = Query(20, ge=1, le=200), db: Session = Depends(account_db)):
    """Agent 调用链（倒序，Agent调用链页面使用）"""
    try:
        return ok(ai_service.get_trace(limit, db))
    except Exception as exc:
        return fail(f"查询调用链失败：{exc}")


@router.get("/conversations")
def conversations(db: Session = Depends(account_db)):
    return ok(ai_service.conversations(db))


@router.get("/history")
def history(
    session_id: str = Query("default", description="会话id"),
    limit: int = Query(20, ge=1, le=200),
    db: Session = Depends(account_db),
):
    """会话历史"""
    try:
        return ok(ai_service.get_chat_history(session_id, limit, db))
    except Exception as exc:
        return fail(f"查询会话历史失败：{exc}")


# ==================== 挂载其余 AI 子路由 ====================
# 放在文件末尾导入，避免循环 import；这样 main.py 只需 include ai_api.router
from api import agent_api, mcp_api, rag_api  # noqa: E402

router.include_router(rag_api.router)
router.include_router(agent_api.router)
router.include_router(mcp_api.router)
