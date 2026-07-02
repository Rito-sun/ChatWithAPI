import json
import time

from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from ..config import settings
from ..db import DEFAULT_TITLES
from ..dependencies import db
from ..llm_client import ask_model_with_messages, stream_model_with_messages
from ..schemas import ChatMessage, DebugInfo, SendMessageReq, SendMessageResp
from .attachment_service import build_user_content, extract_text_from_user_content
from .file_service import build_assistant_content
from .memory_service import suggest_memories_from_turn
from .summary_service import conversation_to_history_dicts, summarize_history, trim_history_to_budget
from .title_service import build_rule_title_from_first_question, suggest_title_from_first_qa


def _history_after_summary_cutoff(conv: dict, history_for_model: list[dict]):
    summary_text = conv.get("summary_text", "") or ""
    summary_upto = conv.get("summary_upto_msg_created_at")
    if summary_upto:
        message_rows = conv.get("message_rows", [])
        history_for_model = [
            history
            for history, row in zip(history_for_model, message_rows)
            if row.get("created_at") > summary_upto
        ]
    return history_for_model, summary_text, summary_upto


def _maybe_update_title(conversation_id: str, user_text: str, assistant_text: str, selected_model: str):
    new_title = ""
    try:
        new_title = suggest_title_from_first_qa(
            user_text=user_text,
            assistant_text=assistant_text,
            max_len=18,
            model_name=selected_model,
        )
    except Exception:
        new_title = ""
    if not new_title:
        new_title = build_rule_title_from_first_question(user_text, max_len=18)
    db.update_conversation_title(conversation_id, new_title)


def _maybe_store_memories(
    req: SendMessageReq,
    user_content: list[dict],
    assistant_text: str,
    user_memories: list[dict],
    selected_model: str,
):
    if not settings.auto_memory_enabled:
        return
    try:
        user_text = extract_text_from_user_content(user_content)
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
    history_for_model = conversation_to_history_dicts(conv)

    prompt_budget = max(
        2048,
        settings.context_window_tokens - settings.context_response_reserved_tokens,
    )

    history_for_model, summary_text, summary_upto = _history_after_summary_cutoff(conv, history_for_model)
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

    assistant_content = build_assistant_content(req.content, assistant_text, selected_model)
    db.add_message(conversation_id, "assistant", assistant_content)

    if title_needs_auto:
        _maybe_update_title(conversation_id, req.content.strip(), assistant_text, selected_model)

    _maybe_store_memories(req, user_content, assistant_text, user_memories, selected_model)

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
        assistant_message=ChatMessage(role="assistant", content=assistant_content),
        debug_info=debug_info,
    )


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
    history_for_model = conversation_to_history_dicts(conv)
    prompt_budget = max(2048, settings.context_window_tokens - settings.context_response_reserved_tokens)
    history_for_model, summary_text, _summary_upto = _history_after_summary_cutoff(conv, history_for_model)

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
    assistant_message_id = db.add_message(conversation_id, "assistant", "正在生成...")

    def event_stream():
        full = []
        last_persist_at = time.monotonic()
        last_persist_len = 0
        try:
            for token in stream_model_with_messages(context_messages, model_name=selected_model):
                full.append(token)
                now_mono = time.monotonic()
                current_len = len(full)
                if (now_mono - last_persist_at) >= 0.8 or (current_len - last_persist_len) >= 24:
                    db.update_message_content(assistant_message_id, "".join(full))
                    last_persist_at = now_mono
                    last_persist_len = current_len
                yield f"data: {json.dumps({'delta': token}, ensure_ascii=False)}\n\n"
            final_text = "".join(full)
            assistant_content = build_assistant_content(req.content, final_text, selected_model)
            db.update_message_content(assistant_message_id, assistant_content)

            if title_needs_auto:
                _maybe_update_title(conversation_id, req.content.strip(), final_text, selected_model)

            _maybe_store_memories(req, user_content, final_text, user_memories, selected_model)

            yield (
                "event: done\ndata: "
                + json.dumps(
                    {
                        "ok": True,
                        "debug_info": debug_info.model_dump(),
                        "assistant_message": ChatMessage(role="assistant", content=assistant_content).model_dump(),
                    },
                    ensure_ascii=False,
                )
                + "\n\n"
            )
        except Exception as exc:
            if full:
                try:
                    db.update_message_content(assistant_message_id, "".join(full))
                except Exception:
                    pass
            err = f"{type(exc).__name__}: {exc}"
            yield f"event: error\ndata: {json.dumps({'error': err}, ensure_ascii=False)}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
