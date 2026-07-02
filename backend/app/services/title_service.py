import re

from ..llm_client import create_chat_completion


def build_auto_title(text: str, attachments: list[dict]) -> str:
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


def build_rule_title_from_first_question(text: str, max_len: int = 18) -> str:
    cleaned = " ".join((text or "").split())
    cleaned = cleaned.strip()
    cleaned = cleaned.removeprefix("请问").removeprefix("帮我").removeprefix("我想").strip()
    if not cleaned:
        return "未命名对话"
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[:max_len].rstrip() + "…"


def suggest_title_from_first_qa(
    user_text: str,
    assistant_text: str,
    max_len: int = 18,
    model_name: str | None = None,
) -> str:
    user_text = (user_text or "").strip()
    assistant_text = (assistant_text or "").strip()
    if not user_text:
        return ""

    system_prompt = (
        "你是对话标题生成器。请根据首轮问答生成一个简洁、具体的中文标题。"
        "要求：仅输出标题本身，不要引号和解释；避免口头词；长度不超过 18 个中文字符。"
    )
    user_prompt = (
        f"用户首问：{user_text[:300]}\n"
        f"助手首答：{assistant_text[:600]}\n"
        "请输出标题："
    )
    resp = create_chat_completion(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        model_name=model_name,
    )
    raw = (resp.choices[0].message.content or "").strip()
    if not raw:
        return ""
    title = raw.splitlines()[0].strip().strip("\"'“”‘’")
    title = re.sub(r"^(请问|帮我|我想|想要|能否|可以吗)\s*", "", title)
    title = " ".join(title.split())
    if len(title) > max_len:
        title = title[:max_len].rstrip()
    return title
