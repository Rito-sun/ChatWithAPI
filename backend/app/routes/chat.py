from fastapi import APIRouter

from ..config import settings
from ..schemas import SendMessageReq, SendMessageResp
from ..services.chat_service import send_message, stream_message


router = APIRouter()


@router.get("/api/models/chat")
def list_chat_models():
    opts = settings.chat_model_options or [settings.openai_model]
    default_model = settings.openai_model if settings.openai_model in opts else opts[0]
    return {
        "default_model": default_model,
        "options": opts,
    }


@router.post("/api/conversations/{conversation_id}/messages", response_model=SendMessageResp)
def send_message_route(conversation_id: str, req: SendMessageReq):
    return send_message(conversation_id, req)


@router.post("/api/conversations/{conversation_id}/messages/stream")
def stream_message_route(conversation_id: str, req: SendMessageReq):
    return stream_message(conversation_id, req)
