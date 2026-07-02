from fastapi import HTTPException

from ..config import settings
from ..db import DEFAULT_TITLES
from ..dependencies import db
from ..llm_client import generate_image, resolve_requested_image_size
from ..schemas import GenerateImageReq
from .attachment_service import build_user_content
from .summary_service import build_context_info
from .title_service import build_rule_title_from_first_question


def generate_conversation_image(conversation_id: str, req: GenerateImageReq):
    if not settings.openai_api_key:
        raise HTTPException(status_code=500, detail="OPENAI_API_KEY is not configured")

    conv = db.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    prompt = req.prompt.strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="Prompt cannot be empty")
    resolved_size, size_auto = resolve_requested_image_size(prompt, req.size)

    try:
        image_msgs = generate_image(
            prompt=prompt,
            size=resolved_size,
            quality=req.quality,
            style=req.style,
            n=req.n,
            attachments=req.attachments,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Upstream image error: {type(exc).__name__}: {exc}") from exc

    if not image_msgs:
        raise HTTPException(status_code=502, detail="Image generation returned no image")

    if conv["title"] in DEFAULT_TITLES:
        db.update_conversation_title(conversation_id, build_rule_title_from_first_question(prompt, max_len=18))

    size_text = f"（自动→{resolved_size}）" if size_auto else f"（{resolved_size}）"
    user_content = build_user_content(f"生成图片（{req.n}张）{size_text}：{prompt}", req.attachments)
    db.add_message(conversation_id, "user", user_content)
    db.add_message(conversation_id, "assistant", image_msgs)

    conv = db.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    return {
        "assistant_message": conv["messages"][-1],
        "context_info": build_context_info(conv, req_user_content=[], req_user_id=req.user_id).model_dump(),
    }
