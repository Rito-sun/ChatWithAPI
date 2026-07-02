from fastapi import APIRouter, HTTPException

from ..dependencies import db
from ..schemas import (
    ConversationDetailResp,
    ConversationSummary,
    CreateConversationReq,
    CreateConversationResp,
    UpdateConversationReq,
)
from ..services.summary_service import build_context_info


router = APIRouter()


@router.post("/api/conversations", response_model=CreateConversationResp)
def create_conversation(req: CreateConversationReq):
    conversation_id = db.create_conversation(req.title or "未命名对话")
    return CreateConversationResp(id=conversation_id)


@router.get("/api/conversations", response_model=list[ConversationSummary])
def list_conversations():
    return db.list_conversations()


@router.get("/api/conversations/{conversation_id}", response_model=ConversationDetailResp)
def get_conversation(conversation_id: str):
    conv = db.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    context_info = build_context_info(conv, req_user_content=[], req_user_id="default")
    conv.pop("message_rows", None)
    conv["context_info"] = context_info
    return conv


@router.patch("/api/conversations/{conversation_id}", response_model=ConversationDetailResp)
def rename_conversation(conversation_id: str, req: UpdateConversationReq):
    if req.title is None and req.is_pinned is None:
        raise HTTPException(status_code=400, detail="No update fields provided")

    if req.title is not None:
        title = req.title.strip()
        if not title:
            raise HTTPException(status_code=400, detail="Title cannot be empty")
        if not db.update_conversation_title(conversation_id, title):
            raise HTTPException(status_code=404, detail="Conversation not found")

    if req.is_pinned is not None:
        if not db.update_conversation_pinned(conversation_id, bool(req.is_pinned)):
            raise HTTPException(status_code=404, detail="Conversation not found")

    conv = db.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    conv.pop("message_rows", None)
    return conv


@router.delete("/api/conversations/{conversation_id}")
def delete_conversation(conversation_id: str):
    if not db.delete_conversation(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"ok": True}
