import tiktoken

from ..config import settings
from ..dependencies import db
from ..llm_client import ask_model_with_messages
from ..schemas import DebugInfo
from .attachment_service import serialize_content


def _get_encoder(model_name: str):
    try:
        return tiktoken.encoding_for_model(model_name)
    except Exception:
        try:
            return tiktoken.get_encoding("cl100k_base")
        except Exception:
            return None


def _rough_token_estimate(text: str) -> int:
    if not text:
        return 0
    return max(1, len(text) // 3)


def _message_text_for_token_count(content):
    if isinstance(content, str):
        return content
    parts = []
    for item in content:
        if not isinstance(item, dict):
            continue
        part_type = item.get("type")
        if part_type == "text":
            parts.append(str(item.get("text", "")))
        elif part_type == "image_url":
            parts.append("[image]")
        elif part_type == "image":
            parts.append("[generated_image]")
        elif part_type == "input_audio":
            parts.append("[audio]")
        elif part_type in {"file_text", "file_blob", "file_url"}:
            name = str(item.get("name", "file")).strip() or "file"
            parts.append(f"[file:{name}]")
    return "\n".join(parts)


def estimate_messages_tokens(messages: list[dict], model_name: str | None = None) -> int:
    encoder = _get_encoder(model_name or settings.openai_model)
    total = 0
    for msg in messages:
        total += 6
        role_text = str(msg.get("role", ""))
        content_text = _message_text_for_token_count(msg.get("content", ""))
        if encoder is None:
            total += _rough_token_estimate(role_text)
            total += _rough_token_estimate(content_text)
        else:
            total += len(encoder.encode(role_text))
            total += len(encoder.encode(content_text))
    total += 3
    return total


def build_memory_system_prompt(memories: list[dict]) -> str:
    if not memories:
        return settings.system_prompt

    lines = [settings.system_prompt, "", "已知用户长期记忆："]
    for item in memories:
        lines.append(f"- {item['key']}: {item['value']} ({item['kind']})")
    return "\n".join(lines)


def build_context_messages(
    history_messages: list[dict],
    user_content: list[dict],
    memories: list[dict],
    summary_text: str,
    recent_messages_keep: int,
):
    system_prompt = build_memory_system_prompt(memories)
    messages = [{"role": "system", "content": system_prompt}]

    if summary_text.strip():
        messages.append(
            {
                "role": "system",
                "content": f"以下是更早历史对话摘要，请在回答时继承其关键信息：\n{summary_text.strip()}",
            }
        )

    recent_history = history_messages[-recent_messages_keep:] if recent_messages_keep > 0 else []
    for msg in recent_history:
        messages.append({"role": msg["role"], "content": serialize_content(msg["content"])})

    messages.append({"role": "user", "content": user_content})
    return messages


def trim_history_to_budget(
    history_messages: list[dict],
    user_content: list[dict],
    memories: list[dict],
    summary_text: str,
    max_prompt_tokens: int,
    recent_messages_keep: int,
):
    keep = max(0, recent_messages_keep)
    while keep >= 0:
        candidate = build_context_messages(
            history_messages=history_messages,
            user_content=user_content,
            memories=memories,
            summary_text=summary_text,
            recent_messages_keep=keep,
        )
        tokens = estimate_messages_tokens(candidate)
        if tokens <= max_prompt_tokens:
            return candidate, keep, tokens
        keep -= 1

    candidate = build_context_messages(
        history_messages=[],
        user_content=user_content,
        memories=memories,
        summary_text=summary_text,
        recent_messages_keep=0,
    )
    tokens = estimate_messages_tokens(candidate)
    return candidate, 0, tokens


def summarize_history(
    summary_text: str,
    older_history_messages: list[dict],
    memories: list[dict],
):
    if not older_history_messages:
        return summary_text

    summary_seed = summary_text.strip() or "(暂无历史摘要)"
    compact_history = []
    for msg in older_history_messages:
        role = msg.get("role", "user")
        text = _message_text_for_token_count(serialize_content(msg.get("content", "")))
        compact_history.append(f"{role}: {text}")

    system_prompt = (
        "你是对话摘要器。请将历史对话压缩为结构化摘要，保留用户目标、约束、偏好、"
        "已确认事实、关键结论和未完成事项。不要编造。"
    )
    user_prompt = (
        f"已有历史摘要:\n{summary_seed}\n\n"
        f"新增待压缩历史:\n{chr(10).join(compact_history)}\n\n"
        "请输出更新后的精炼摘要，控制在 300-500 中文字。"
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    return ask_model_with_messages(messages)


def conversation_to_history_dicts(conv: dict):
    out = []
    for message in conv["messages"]:
        out.append(
            {
                "role": message.role,
                "content": message.content.model_dump() if hasattr(message.content, "model_dump") else message.content,
            }
        )
    return out


def build_context_info(conv: dict, req_user_content: list[dict] | None = None, req_user_id: str = "default"):
    history_for_model = conversation_to_history_dicts(conv)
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
