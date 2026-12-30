"""用電小助手 API (本機展示版,預設關閉;ASSISTANT_ENABLED=1 啟用)。

GET  /api/assistant/status  是否啟用 / Ollama 是否可用
POST /api/assistant/chat    問一句 → 結構化回答 (結論由程式判定,非模型產生)
"""
from fastapi import APIRouter, HTTPException

from webapi.schemas import AssistantReply, AssistantRequest, AssistantStatus
from webapi.services import assistant_service as svc

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


@router.get("/status", response_model=AssistantStatus)
def status() -> AssistantStatus:
    return svc.get_status()


@router.post("/chat", response_model=AssistantReply)
def chat(req: AssistantRequest) -> AssistantReply:
    if not svc.enabled():
        raise HTTPException(404, "小助手未啟用")
    try:
        return svc.chat(req.message, req.context)
    except svc.AssistantOffline as exc:
        raise HTTPException(503, "小助手目前離線,請確認 Ollama 已啟動") from exc
