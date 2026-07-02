import json
import re

from ..llm_client import create_chat_completion


_VALID_KINDS = {"preference", "fact", "instruction"}


def _extract_json_blob(text: str):
    text = text.strip()
    if not text:
        return None

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    fence_match = re.search(r"```(?:json)?\s*(\[.*?\]|\{.*?\})\s*```", text, re.S)
    if fence_match:
        try:
            return json.loads(fence_match.group(1))
        except json.JSONDecodeError:
            return None

    bracket_match = re.search(r"(\[\s*\{.*\}\s*\])", text, re.S)
    if bracket_match:
        try:
            return json.loads(bracket_match.group(1))
        except json.JSONDecodeError:
            return None

    return None


def _normalize_candidates(raw, min_confidence: float):
    if isinstance(raw, dict):
        raw = raw.get("memories", [])
    if not isinstance(raw, list):
        return []

    out = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key", "")).strip()
        value = str(item.get("value", "")).strip()
        kind = str(item.get("kind", "fact")).strip().lower()
        try:
            confidence = float(item.get("confidence", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0

        if not key or not value:
            continue
        if kind not in _VALID_KINDS:
            kind = "fact"
        if confidence < min_confidence:
            continue

        out.append(
            {
                "key": key[:80],
                "value": value[:280],
                "kind": kind,
                "confidence": min(1.0, max(0.0, confidence)),
            }
        )
    return out


def _has_explicit_memory_request(text: str) -> bool:
    normalized = " ".join((text or "").split())
    if not normalized:
        return False

    direct_phrases = (
        "请记住",
        "帮我记住",
        "麻烦记住",
        "务必记住",
        "一定要记住",
        "记一下",
        "帮我记一下",
        "记一记",
        "存入记忆",
        "写进记忆",
        "保存到记忆",
        "记到记忆里",
        "记进记忆",
        "记住下面",
        "记住以下",
        "记住接下来",
        "记住这段",
        "记住这些",
        "以后记住",
    )
    if any(phrase in normalized for phrase in direct_phrases):
        return True
    if normalized.startswith("记住") and not normalized.startswith(("记住了", "记住过")):
        return True
    if re.search(r"把.{0,24}(记住|存入记忆|写进记忆|保存到记忆|记到记忆里|记进记忆)", normalized):
        return True
    return False


def _extract_explicit_identity_memory(text: str):
    normalized = " ".join((text or "").split())
    if not normalized:
        return None

    patterns = (
        r"(?:我叫|我的名字是|叫我|请叫我|你可以叫我)\s*([A-Za-z0-9_\u4e00-\u9fff·\-]{1,24})",
        r"记住(?:我叫|我的名字是|叫我|请叫我|你可以叫我)\s*([A-Za-z0-9_\u4e00-\u9fff·\-]{1,24})",
    )
    for pattern in patterns:
        match = re.search(pattern, normalized)
        if not match:
            continue
        value = match.group(1).strip("，。！？；,.;:：\"'“”‘’()[]{}<> ")
        if not value or value in {"一下", "一下子"}:
            continue
        return {
            "key": "姓名",
            "value": value,
            "kind": "fact",
            "confidence": 0.99,
        }
    return None


def suggest_memories_from_turn(
    user_text: str,
    assistant_text: str,
    existing_memories: list[dict],
    max_items: int,
    min_confidence: float,
    model_name: str | None = None,
):
    user_text = (user_text or "").strip()
    if not user_text:
        return []

    if not _has_explicit_memory_request(user_text):
        return []

    existing_keys = [m.get("key", "") for m in existing_memories if m.get("key")]
    system_prompt = (
        "你是记忆抽取器。只有在用户明确要求记住/存入记忆时，才提取适合长期保存的用户记忆。"
        "优先提取姓名、长期偏好、固定事实或明确长期指令，不要提取临时任务。"
        "输出必须是 JSON 数组，每项字段为 key,value,kind,confidence。"
        "kind 只能是 preference/fact/instruction，confidence 范围 0-1。"
        "如果没有可提取记忆，输出 []。"
    )

    user_prompt = (
        f"已有记忆键: {existing_keys}\n"
        f"用户输入: {user_text}\n"
        f"助手回复: {assistant_text}\n"
        f"最多输出 {max_items} 条记忆。"
    )

    candidates = []
    direct_identity = _extract_explicit_identity_memory(user_text)
    if direct_identity:
        candidates.append(direct_identity)

    resp = create_chat_completion(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        model_name=model_name,
    )
    raw_text = resp.choices[0].message.content or "[]"
    raw_json = _extract_json_blob(raw_text)
    model_candidates = _normalize_candidates(raw_json, min_confidence)

    seen_keys = {item["key"] for item in candidates if item.get("key")}
    for item in model_candidates:
        key = item.get("key", "")
        if key and key in seen_keys:
            continue
        candidates.append(item)
        if key:
            seen_keys.add(key)
        if len(candidates) >= max_items:
            break

    return candidates[:max_items]
