from pathlib import Path
import json
import sys
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .db import DB, DEFAULT_TITLES
from .llm_client import (
    ask_model_with_messages,
    build_user_content,
    generate_image,
    resolve_requested_image_size,
    suggest_title_from_first_qa,
    stream_model_with_messages,
    summarize_history,
    suggest_memories_from_turn,
    trim_history_to_budget,
)
from .schemas import (
    ChatMessage,
    ConversationDetailResp,
    ConversationSummary,
    CreateConversationReq,
    CreateConversationResp,
    CreateMemoryReq,
    GenerateImageReq,
    DebugInfo,
    MemoryItem,
    SendMessageReq,
    SendMessageResp,
    UpdateConversationReq,
    UpdateMemoryReq,
)

app = FastAPI(title="ChatGPT-like App")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

db = DB(settings.database_path)


def _build_auto_title(text: str, attachments: list[dict]) -> str:
    cleaned = " ".join(text.split())
    if cleaned:
        return cleaned[:24].rstrip() + ("…" if len(cleaned) > 24 else "")

    kinds = {item.get("type") for item in attachments}
    if "image_url" in kinds and "input_audio" in kinds:
        return "图片和音频对话"
    if "image_url" in kinds:
        return "图片对话"
    if "input_audio" in kinds:
        return "音频对话"
    return "多模态对话"


def _build_rule_title_from_first_question(text: str, max_len: int = 18) -> str:
    cleaned = " ".join((text or "").split())
    cleaned = cleaned.strip()
    cleaned = cleaned.removeprefix("请问").removeprefix("帮我").removeprefix("我想").strip()
    if not cleaned:
        return "未命名对话"
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[:max_len].rstrip() + "…"


def _extract_text_from_user_content(user_content: list[dict]) -> str:
    texts = []
    for part in user_content:
        if part.get("type") == "text" and part.get("text"):
            texts.append(str(part["text"]))
    return "\n".join(texts).strip()


def _to_history_dicts(conv: dict):
    out = []
    for m in conv["messages"]:
        out.append(
            {
                "role": m.role,
                "content": m.content.model_dump() if hasattr(m.content, "model_dump") else m.content,
            }
        )
    return out


def _build_context_info(conv: dict, req_user_content: list[dict] | None = None, req_user_id: str = "default"):
    history_for_model = _to_history_dicts(conv)
    prompt_budget = max(2048, settings.context_window_tokens - settings.context_response_reserved_tokens)
    summary_text = conv.get("summary_text", "") or ""
    summary_upto = conv.get("summary_upto_msg_created_at")
    if summary_upto:
        message_rows = conv.get("message_rows", [])
        history_for_model = [h for h, row in zip(history_for_model, message_rows) if row.get("created_at") > summary_upto]

    user_content = req_user_content or []
    user_memories = db.list_memories(req_user_id)
    _, used_recent, estimated_tokens = trim_history_to_budget(
        history_messages=history_for_model,
        user_content=user_content,
        memories=user_memories,
        summary_text=summary_text,
        max_prompt_tokens=prompt_budget,
        recent_messages_keep=settings.summary_recent_messages,
    )
    trigger_tokens = int(prompt_budget * settings.summary_trigger_ratio)
    return DebugInfo(
        prompt_budget_tokens=prompt_budget,
        estimated_prompt_tokens=estimated_tokens,
        trigger_tokens=trigger_tokens,
        used_recent_messages=used_recent,
        total_history_messages=len(history_for_model),
        summary_triggered=estimated_tokens >= trigger_tokens and len(history_for_model) > settings.summary_recent_messages,
        summary_updated=False,
    )


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/models/chat")
def list_chat_models():
    opts = settings.chat_model_options or [settings.openai_model]
    default_model = settings.openai_model if settings.openai_model in opts else opts[0]
    return {
        "default_model": default_model,
        "options": opts,
    }


@app.post("/api/conversations", response_model=CreateConversationResp)
def create_conversation(req: CreateConversationReq):
    conversation_id = db.create_conversation(req.title or "未命名对话")
    return CreateConversationResp(id=conversation_id)


@app.get("/api/conversations", response_model=list[ConversationSummary])
def list_conversations():
    return db.list_conversations()


@app.get("/api/conversations/{conversation_id}", response_model=ConversationDetailResp)
def get_conversation(conversation_id: str):
    conv = db.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    context_info = _build_context_info(conv, req_user_content=[], req_user_id="default")
    conv.pop("message_rows", None)
    conv["context_info"] = context_info
    return conv


@app.patch("/api/conversations/{conversation_id}", response_model=ConversationDetailResp)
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


@app.delete("/api/conversations/{conversation_id}")
def delete_conversation(conversation_id: str):
    if not db.delete_conversation(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"ok": True}


@app.get("/api/memories", response_model=list[MemoryItem])
def list_memories(user_id: str = "default"):
    return db.list_memories(user_id)


@app.post("/api/memories", response_model=MemoryItem)
def create_memory(req: CreateMemoryReq):
    db.create_memory(req.user_id, req.key, req.value, req.kind, req.confidence)
    items = db.list_memories(req.user_id)
    for item in items:
        if item["key"] == req.key:
            return item
    raise HTTPException(status_code=500, detail="Failed to create memory")


@app.patch("/api/memories/{memory_id}", response_model=MemoryItem)
def update_memory(memory_id: str, req: UpdateMemoryReq):
    if not db.update_memory(memory_id, req.key, req.value, req.kind, req.confidence):
        raise HTTPException(status_code=404, detail="Memory not found")
    for item in db.list_memories("default"):
        if item["id"] == memory_id:
            return item
    raise HTTPException(status_code=404, detail="Memory not found")


@app.delete("/api/memories/{memory_id}")
def delete_memory(memory_id: str):
    if not db.delete_memory(memory_id):
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"ok": True}


@app.post("/api/conversations/{conversation_id}/messages", response_model=SendMessageResp)
def send_message(conversation_id: str, req: SendMessageReq):
    if not settings.openai_api_key:
        raise HTTPException(status_code=500, detail="OPENAI_API_KEY is not configured")

    conv = db.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    selected_model = (req.model or settings.openai_model).strip()

    user_content = build_user_content(req.content, req.attachments)
    if not user_content:
        raise HTTPException(status_code=400, detail="Empty message")

    user_memories = db.list_memories(req.user_id)

    title_needs_auto = conv["title"] in DEFAULT_TITLES

    db.add_message(conversation_id, "user", user_content)

    conv = db.get_conversation(conversation_id)
    history_for_model = _to_history_dicts(conv)

    prompt_budget = max(
        2048,
        settings.context_window_tokens - settings.context_response_reserved_tokens,
    )

    summary_text = conv.get("summary_text", "") or ""
    summary_upto = conv.get("summary_upto_msg_created_at")

    if summary_upto:
        message_rows = conv.get("message_rows", [])
        history_for_model = [
            h for h, row in zip(history_for_model, message_rows) if row.get("created_at") > summary_upto
        ]

    context_messages, used_recent, estimated_tokens = trim_history_to_budget(
        history_messages=history_for_model,
        user_content=user_content,
        memories=user_memories,
        summary_text=summary_text,
        max_prompt_tokens=prompt_budget,
        recent_messages_keep=settings.summary_recent_messages,
    )

    trigger_tokens = int(prompt_budget * settings.summary_trigger_ratio)
    summary_triggered = False
    summary_updated = False

    if (
        settings.summary_enabled
        and estimated_tokens >= trigger_tokens
        and len(history_for_model) > settings.summary_recent_messages
    ):
        summary_triggered = True
        older_count = max(0, len(history_for_model) - settings.summary_recent_messages)
        older_history = history_for_model[:older_count]
        if older_history:
            try:
                new_summary = summarize_history(
                    summary_text=summary_text,
                    older_history_messages=older_history,
                    memories=user_memories,
                )
                cutoff_rows = conv.get("message_rows", [])
                cutoff_idx = min(older_count - 1, len(cutoff_rows) - 1)
                cutoff_time = cutoff_rows[cutoff_idx]["created_at"] if cutoff_idx >= 0 else summary_upto
                db.update_conversation_summary(conversation_id, new_summary, cutoff_time)
                summary_text = new_summary
                summary_updated = True

                trimmed_history = history_for_model[older_count:]
                context_messages, used_recent, estimated_tokens = trim_history_to_budget(
                    history_messages=trimmed_history,
                    user_content=user_content,
                    memories=user_memories,
                    summary_text=summary_text,
                    max_prompt_tokens=prompt_budget,
                    recent_messages_keep=settings.summary_recent_messages,
                )
            except Exception:
                pass

    if settings.token_trim_enabled and estimated_tokens > prompt_budget:
        context_messages, used_recent, estimated_tokens = trim_history_to_budget(
            history_messages=history_for_model,
            user_content=user_content,
            memories=user_memories,
            summary_text=summary_text,
            max_prompt_tokens=prompt_budget,
            recent_messages_keep=max(0, used_recent - 2),
        )

    try:
        assistant_text = ask_model_with_messages(context_messages, model_name=selected_model)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Upstream model error: {exc}") from exc

    db.add_message(conversation_id, "assistant", assistant_text)

    if title_needs_auto:
        user_text_for_title = req.content.strip()
        new_title = ""
        try:
            new_title = suggest_title_from_first_qa(
                user_text=user_text_for_title,
                assistant_text=assistant_text,
                max_len=18,
                model_name=selected_model,
            )
        except Exception:
            new_title = ""
        if not new_title:
            new_title = _build_rule_title_from_first_question(user_text_for_title, max_len=18)
        db.update_conversation_title(conversation_id, new_title)

    if settings.auto_memory_enabled:
        try:
            user_text = _extract_text_from_user_content(user_content)
            candidates = suggest_memories_from_turn(
                user_text=user_text,
                assistant_text=assistant_text,
                existing_memories=user_memories,
                max_items=settings.auto_memory_max_items,
                min_confidence=settings.auto_memory_min_confidence,
                model_name=selected_model,
            )
            for item in candidates:
                db.create_memory(
                    user_id=req.user_id,
                    key=item["key"],
                    value=item["value"],
                    kind=item["kind"],
                    confidence=item["confidence"],
                )
        except Exception:
            pass

    debug_info = DebugInfo(
        prompt_budget_tokens=prompt_budget,
        estimated_prompt_tokens=estimated_tokens,
        trigger_tokens=trigger_tokens,
        used_recent_messages=used_recent,
        total_history_messages=len(history_for_model),
        summary_triggered=summary_triggered,
        summary_updated=summary_updated,
    )

    return SendMessageResp(
        assistant_message=ChatMessage(role="assistant", content=assistant_text),
        debug_info=debug_info,
    )


@app.post("/api/conversations/{conversation_id}/messages/stream")
def stream_message(conversation_id: str, req: SendMessageReq):
    if not settings.openai_api_key:
        raise HTTPException(status_code=500, detail="OPENAI_API_KEY is not configured")

    conv = db.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    selected_model = (req.model or settings.openai_model).strip()

    user_content = build_user_content(req.content, req.attachments)
    if not user_content:
        raise HTTPException(status_code=400, detail="Empty message")

    user_memories = db.list_memories(req.user_id)
    title_needs_auto = conv["title"] in DEFAULT_TITLES
    db.add_message(conversation_id, "user", user_content)

    conv = db.get_conversation(conversation_id)
    history_for_model = _to_history_dicts(conv)
    prompt_budget = max(2048, settings.context_window_tokens - settings.context_response_reserved_tokens)
    summary_text = conv.get("summary_text", "") or ""
    summary_upto = conv.get("summary_upto_msg_created_at")
    if summary_upto:
        message_rows = conv.get("message_rows", [])
        history_for_model = [h for h, row in zip(history_for_model, message_rows) if row.get("created_at") > summary_upto]

    context_messages, used_recent, estimated_tokens = trim_history_to_budget(
        history_messages=history_for_model,
        user_content=user_content,
        memories=user_memories,
        summary_text=summary_text,
        max_prompt_tokens=prompt_budget,
        recent_messages_keep=settings.summary_recent_messages,
    )
    trigger_tokens = int(prompt_budget * settings.summary_trigger_ratio)
    debug_info = DebugInfo(
        prompt_budget_tokens=prompt_budget,
        estimated_prompt_tokens=estimated_tokens,
        trigger_tokens=trigger_tokens,
        used_recent_messages=used_recent,
        total_history_messages=len(history_for_model),
        summary_triggered=estimated_tokens >= trigger_tokens and len(history_for_model) > settings.summary_recent_messages,
        summary_updated=False,
    )

    def event_stream():
        full = []
        try:
            for token in stream_model_with_messages(context_messages, model_name=selected_model):
                full.append(token)
                yield f"data: {json.dumps({'delta': token}, ensure_ascii=False)}\n\n"
            final_text = "".join(full)
            db.add_message(conversation_id, "assistant", final_text)

            if title_needs_auto:
                user_text_for_title = req.content.strip()
                new_title = ""
                try:
                    new_title = suggest_title_from_first_qa(
                        user_text=user_text_for_title,
                        assistant_text=final_text,
                        max_len=18,
                        model_name=selected_model,
                    )
                except Exception:
                    new_title = ""
                if not new_title:
                    new_title = _build_rule_title_from_first_question(user_text_for_title, max_len=18)
                db.update_conversation_title(conversation_id, new_title)

            if settings.auto_memory_enabled:
                try:
                    user_text = _extract_text_from_user_content(user_content)
                    candidates = suggest_memories_from_turn(
                        user_text=user_text,
                        assistant_text=final_text,
                        existing_memories=user_memories,
                        max_items=settings.auto_memory_max_items,
                        min_confidence=settings.auto_memory_min_confidence,
                        model_name=selected_model,
                    )
                    for item in candidates:
                        db.create_memory(
                            user_id=req.user_id,
                            key=item["key"],
                            value=item["value"],
                            kind=item["kind"],
                            confidence=item["confidence"],
                        )
                except Exception:
                    pass

            yield f"event: done\ndata: {json.dumps({'ok': True, 'debug_info': debug_info.model_dump()}, ensure_ascii=False)}\n\n"
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"
            yield f"event: error\ndata: {json.dumps({'error': err}, ensure_ascii=False)}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.post("/api/conversations/{conversation_id}/image")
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
        db.update_conversation_title(conversation_id, _build_rule_title_from_first_question(prompt, max_len=18))

    size_text = f"（自动→{resolved_size}）" if size_auto else f"（{resolved_size}）"
    user_content = build_user_content(f"生成图片（{req.n}张）{size_text}：{prompt}", req.attachments)
    db.add_message(conversation_id, "user", user_content)
    db.add_message(conversation_id, "assistant", image_msgs)

    conv = db.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    return {
        "assistant_message": conv["messages"][-1],
        "context_info": _build_context_info(conv, req_user_content=[], req_user_id=req.user_id).model_dump(),
    }


def _frontend_dir() -> Path:
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        meipass_dir = Path(getattr(sys, "_MEIPASS", exe_dir))
        for candidate in (exe_dir / "frontend", meipass_dir / "frontend"):
            if candidate.exists():
                return candidate
        return exe_dir / "frontend"
    return Path(__file__).resolve().parents[2] / "frontend"


frontend_dir = _frontend_dir()
app.mount("/assets", StaticFiles(directory=frontend_dir), name="assets")


@app.get("/")
def index():
    return FileResponse(frontend_dir / "index.html", headers={"Cache-Control": "no-store"})
