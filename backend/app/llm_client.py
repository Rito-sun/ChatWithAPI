import json
import re
import time
from base64 import b64decode, b64encode
from io import BytesIO
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import tiktoken
from openai import APITimeoutError, OpenAI, RateLimitError

from .config import settings

client = OpenAI(api_key=settings.openai_api_key, base_url=settings.openai_base_url)
image_client = OpenAI(api_key=settings.openai_image_api_key, base_url=settings.openai_image_base_url)

_VALID_KINDS = {"preference", "fact", "instruction"}
_FILE_TEXT_MAX_CHARS = 12000

_API_IMAGE_SIZES = {
    "1024x1024",
    "1024x1536",
    "1536x1024",
    "1024x1792",
    "1792x1024",
}
_APP_IMAGE_SIZES = {
    "1024x1024",
    "1024x1536",
    "1536x1024",
    "1024x1792",
    "1792x1024",
    "1365x1024",
    "1024x1365",
    "1280x1024",
    "1024x1280",
    "1536x768",
    "768x1536",
    "1536x658",
    "658x1536",
}


def _parse_size(size: str):
    try:
        w_str, h_str = str(size).lower().split("x", 1)
        w, h = int(w_str), int(h_str)
        if w > 0 and h > 0:
            return w, h
    except Exception:
        pass
    return 1024, 1024


def _closest_api_size(target_size: str):
    tw, th = _parse_size(target_size)
    target_ratio = tw / th
    best = "1024x1024"
    best_score = None
    for candidate in _API_IMAGE_SIZES:
        cw, ch = _parse_size(candidate)
        ratio_diff = abs((cw / ch) - target_ratio)
        area_diff = abs((cw * ch) - (tw * th))
        score = (ratio_diff, area_diff)
        if best_score is None or score < best_score:
            best = candidate
            best_score = score
    return best


def _fit_image_b64_to_size(source_b64: str, target_size: str):
    if not source_b64:
        return None
    try:
        from PIL import Image, ImageOps
    except Exception:
        return None


def _pick_auto_size_by_ratio(ratio: float):
    if ratio >= 2.2:
        return "1536x658"
    if ratio >= 1.8:
        return "1536x768"
    if ratio >= 1.5:
        return "1792x1024"
    if ratio >= 1.28:
        return "1536x1024"
    if ratio >= 1.12:
        return "1365x1024"
    if ratio <= 1 / 2.2:
        return "658x1536"
    if ratio <= 1 / 1.8:
        return "768x1536"
    if ratio <= 1 / 1.5:
        return "1024x1792"
    if ratio <= 1 / 1.28:
        return "1024x1536"
    if ratio <= 1 / 1.12:
        return "1024x1365"
    return "1024x1024"


def resolve_requested_image_size(prompt: str, size: str):
    raw = str(size or "auto").strip().lower()
    if raw != "auto":
        if raw in _APP_IMAGE_SIZES:
            return raw, False
        return "1024x1024", False

    text = (prompt or "").lower()
    landscape_heavy = [
        "横幅", "banner", "封面", "cover", "全景", "panorama", "wide",
        "电影感", "cinematic", "landscape", "风景", "信封", "envelope",
        "youtube", "横版", "wallpaper desktop", "desktop wallpaper",
    ]
    portrait_heavy = [
        "海报", "poster", "手机壁纸", "phone wallpaper", "竖版", "portrait",
        "人像", "人物全身", "story", "reels", "shorts",
    ]
    square_heavy = [
        "logo", "图标", "头像", "icon", "square", "方图", "贴纸", "sticker",
    ]

    if any(k in text for k in square_heavy):
        return "1024x1024", True
    if any(k in text for k in landscape_heavy):
        if "21:9" in text or "ultrawide" in text:
            return "1536x658", True
        if "2:1" in text:
            return "1536x768", True
        return "1792x1024", True
    if any(k in text for k in portrait_heavy):
        if "9:21" in text:
            return "658x1536", True
        if "1:2" in text:
            return "768x1536", True
        return "1024x1792", True
    return "1024x1024", True

    tw, th = _parse_size(target_size)
    try:
        raw = b64decode(source_b64)
        with Image.open(BytesIO(raw)) as img:
            fitted = ImageOps.fit(
                img,
                (tw, th),
                method=Image.Resampling.LANCZOS,
                centering=(0.5, 0.5),
            )
            out = BytesIO()
            fitted.save(out, format="PNG")
            return b64encode(out.getvalue()).decode("ascii")
    except Exception:
        return None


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
    # 当 tiktoken 在打包环境不可用时的保守兜底估算。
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


def _decode_data_url_bytes(data_url: str):
    if not data_url.startswith("data:"):
        return None
    parts = data_url.split(",", 1)
    if len(parts) != 2:
        return None
    try:
        return b64decode(parts[1])
    except Exception:
        return None


def _decode_text_bytes(raw: bytes):
    if not raw:
        return ""
    for enc in ("utf-8-sig", "utf-8", "gb18030", "utf-16"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("latin-1", errors="ignore")


def _extract_docx_text(raw: bytes):
    try:
        with ZipFile(BytesIO(raw)) as zf:
            xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
    except Exception:
        return ""
    xml = xml.replace("</w:p>", "\n").replace("</w:tr>", "\n")
    txt = re.sub(r"<[^>]+>", "", xml)
    return re.sub(r"\n{3,}", "\n\n", txt).strip()


def _extract_pptx_text(raw: bytes):
    try:
        with ZipFile(BytesIO(raw)) as zf:
            slide_names = [
                name for name in zf.namelist()
                if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)
            ]
            slide_names.sort(key=lambda name: int(re.search(r"slide(\d+)\.xml$", name).group(1)))

            texts = []
            ns = {
                "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
                "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
            }
            for slide_name in slide_names:
                try:
                    slide_xml = zf.read(slide_name)
                    root = ET.fromstring(slide_xml)
                except Exception:
                    continue
                slide_text = []
                for node in root.findall(".//a:t", ns):
                    value = (node.text or "").strip()
                    if value:
                        slide_text.append(value)
                if slide_text:
                    texts.append("\n".join(slide_text))
            return "\n\n".join(texts).strip()
    except Exception:
        return ""


def _extract_pdf_text(raw: bytes):
    try:
        from pypdf import PdfReader
    except Exception:
        return ""
    try:
        reader = PdfReader(BytesIO(raw))
        texts = []
        for page in reader.pages:
            texts.append(page.extract_text() or "")
        return "\n".join(texts).strip()
    except Exception:
        return ""


def _extract_xlsx_text(raw: bytes):
    try:
        from openpyxl import load_workbook
    except Exception:
        return ""
    try:
        wb = load_workbook(filename=BytesIO(raw), read_only=True, data_only=True)
    except Exception:
        return ""

    chunks = []
    max_sheets = 5
    max_rows_per_sheet = 200
    max_cols_per_row = 30
    for sheet in wb.worksheets[:max_sheets]:
        chunks.append(f"[Sheet] {sheet.title}")
        row_count = 0
        for row in sheet.iter_rows(values_only=True):
            row_count += 1
            if row_count > max_rows_per_sheet:
                chunks.append("... (rows truncated)")
                break
            cells = []
            for value in row[:max_cols_per_row]:
                if value is None:
                    cells.append("")
                else:
                    cells.append(str(value))
            chunks.append("\t".join(cells).rstrip())
        chunks.append("")
    return "\n".join(chunks).strip()


def _file_attachment_to_text(item: dict):
    name = str(item.get("name", "附件"))
    data_url = str(item.get("data", ""))
    raw = _decode_data_url_bytes(data_url)
    if raw is None:
        return ""

    lower_name = name.lower()
    if lower_name.endswith(".txt"):
        return _decode_text_bytes(raw)
    if lower_name.endswith(".md") or lower_name.endswith(".markdown"):
        return _decode_text_bytes(raw)
    if lower_name.endswith(".csv"):
        return _decode_text_bytes(raw)
    if lower_name.endswith(".json"):
        return _decode_text_bytes(raw)
    if lower_name.endswith(".docx"):
        return _extract_docx_text(raw)
    if lower_name.endswith(".pptx"):
        return _extract_pptx_text(raw)
    if lower_name.endswith(".xlsx"):
        return _extract_xlsx_text(raw)
    if lower_name.endswith(".pdf"):
        return _extract_pdf_text(raw)
    if lower_name.endswith(".doc"):
        return _decode_text_bytes(raw)
    if lower_name.endswith(".ppt"):
        return ""

    mime = str(item.get("mime", "")).lower()
    if mime.startswith("text/"):
        return _decode_text_bytes(raw)
    if mime in {"application/json"}:
        return _decode_text_bytes(raw)
    if mime in {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}:
        return _extract_xlsx_text(raw)
    if mime in {"application/vnd.openxmlformats-officedocument.presentationml.presentation"}:
        return _extract_pptx_text(raw)
    return ""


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


def build_user_content(text: str, attachments: list[dict]):
    content = []
    if text.strip():
        content.append({"type": "text", "text": text})

    for item in attachments:
        t = item.get("type")
        if t == "image_url":
            content.append(
                {
                    "type": "image_url",
                    "image_url": {
                        "url": item["url"],
                        "detail": item.get("detail", "low"),
                    },
                }
            )
        elif t == "image":
            image_data = item.get("image") or {}
            content.append(
                {
                    "type": "image",
                    "image": {
                        "b64_json": image_data.get("b64_json", ""),
                        "mime_type": image_data.get("mime_type", "image/png"),
                    },
                }
            )
        elif t == "input_audio":
            content.append(
                {
                    "type": "input_audio",
                    "input_audio": {
                        "data": item["data"],
                        "format": item.get("format", "wav"),
                    },
                }
            )
        elif t == "file_text":
            name = str(item.get("name", "附件"))
            body = str(item.get("text", "")).strip()
            if body:
                content.append(
                    {
                        "type": "text",
                        "text": f"附件《{name}》内容：\n{body[:_FILE_TEXT_MAX_CHARS]}",
                    }
                )
        elif t == "file_blob":
            name = str(item.get("name", "附件"))
            extracted = _file_attachment_to_text(item).strip()
            if extracted:
                content.append(
                    {
                        "type": "text",
                        "text": f"附件《{name}》内容：\n{extracted[:_FILE_TEXT_MAX_CHARS]}",
                    }
                )
            else:
                content.append(
                    {
                        "type": "text",
                        "text": f"附件《{name}》已上传，但内容无法解析，请优先使用 txt/md/html/docx/pdf 或直接粘贴关键文本。",
                    }
                )
    return content


def serialize_content(content):
    if isinstance(content, str):
        return content
    serialized = []
    for item in content:
        if not isinstance(item, dict) and hasattr(item, "model_dump"):
            item = item.model_dump()
        if isinstance(item, dict) and item.get("type") == "image":
            serialized.append({"type": "text", "text": "[generated_image]"})
            continue
        if isinstance(item, dict) and item.get("type") in {"file_text", "file_blob", "file_url"}:
            name = str(item.get("name", "file")).strip() or "file"
            serialized.append({"type": "text", "text": f"[file:{name}]"})
            continue
        serialized.append(item)
    return serialized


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


def ask_model_with_messages(messages: list[dict], model_name: str | None = None) -> str:
    model = (model_name or settings.openai_model).strip()
    resp = client.chat.completions.create(
        model=model,
        messages=messages,
    )
    return resp.choices[0].message.content or ""


def synthesize_file_body(
    user_text: str,
    assistant_text: str,
    file_format: str,
    model_name: str | None = None,
) -> str:
    model = (model_name or settings.openai_model).strip()
    fmt = (file_format or "").strip().lower() or "txt"
    if fmt not in {"txt", "md", "pdf", "html", "docx"}:
        fmt = "txt"

    if fmt == "md":
        format_hint = "Markdown"
    elif fmt == "html":
        format_hint = "HTML body fragment"
    else:
        format_hint = "plain text"

    system_prompt = (
        "你是文件正文生成器。你的任务是把用户需求和上一轮回答整理成可直接写入文件的正文。"
        f"目标文件格式是 {fmt}，请输出适合 {format_hint} 的内容。"
        "只输出正文，不要前言、解释、道歉、总结、标题说明、代码块围栏或 Markdown 外壳。"
        "如果上一轮回答里有说明性文字，只保留实际内容。"
        "如果用户要求的是诗词、列表或分段内容，请直接按最终文件内容排版。"
    )
    user_prompt = (
        f"用户需求:\n{user_text.strip()}\n\n"
        f"上一轮回答:\n{assistant_text.strip()}\n\n"
        "请输出可直接保存到文件的正文："
    )
    resp = client.chat.completions.create(
        model=model,
        temperature=0,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    )
    return (resp.choices[0].message.content or "").strip()


def stream_model_with_messages(messages: list[dict], model_name: str | None = None):
    model = (model_name or settings.openai_model).strip()
    stream = client.chat.completions.create(
        model=model,
        messages=messages,
        stream=True,
    )
    for chunk in stream:
        if not getattr(chunk, "choices", None):
            continue
        delta = chunk.choices[0].delta
        text = getattr(delta, "content", None)
        if text:
            yield text


def _extract_first_image_bytes(attachments: list[dict] | None):
    if not attachments:
        return None
    for item in attachments:
        if not isinstance(item, dict):
            continue
        if item.get("type") != "image_url":
            continue
        url = str(item.get("url", ""))
        if not url.startswith("data:"):
            continue
        parts = url.split(",", 1)
        if len(parts) != 2:
            continue
        try:
            raw = b64decode(parts[1])
        except Exception:
            continue
        bio = BytesIO(raw)
        bio.name = "reference.png"
        return bio
    return None


def generate_image(
    prompt: str,
    size: str = "1024x1024",
    quality: str = "standard",
    style: str = "vivid",
    n: int = 1,
    attachments: list[dict] | None = None,
):
    n = max(1, min(4, int(n or 1)))
    requested_size = str(size or "1024x1024")
    upstream_size = requested_size if requested_size in _API_IMAGE_SIZES else _closest_api_size(requested_size)
    images = []
    last_exc = None
    ref_image = _extract_first_image_bytes(attachments)
    per_image_timeout_seconds = 600
    # 文生图一次请求可返回多张，按张数线性放大超时。
    # 参考图编辑模式是逐张请求，单次按每张 10 分钟，总体也会随 n 放大。
    timeout_seconds = per_image_timeout_seconds * (n if ref_image is None else 1)

    def _call_once():
        if ref_image is not None:
            ref_image.seek(0)
            return image_client.images.edit(
                model=settings.openai_image_model,
                image=ref_image,
                prompt=prompt,
                size=upstream_size,
                timeout=timeout_seconds,
            )
        return image_client.images.generate(
            model=settings.openai_image_model,
            prompt=prompt,
            size=upstream_size,
            quality=quality,
            style=style,
            n=n,
            timeout=timeout_seconds,
        )

    for attempt in range(4):
        try:
            if ref_image is not None:
                raw_images = []
                for _ in range(n):
                    resp = _call_once()
                    if getattr(resp, "data", None):
                        raw_images.append(resp.data[0])
            else:
                resp = _call_once()
                raw_images = list(getattr(resp, "data", []) or [])

            images = []
            for image in raw_images:
                b64 = getattr(image, "b64_json", None)
                url = getattr(image, "url", None)
                if b64 and upstream_size != requested_size:
                    fitted = _fit_image_b64_to_size(b64, requested_size)
                    if fitted:
                        b64 = fitted
                        url = None
                if not b64 and not url:
                    continue
                images.append(
                    {
                        "type": "image",
                        "image": {
                            "b64_json": b64,
                            "url": url,
                            "mime_type": "image/png",
                        },
                    }
                )
            if images:
                break
        except APITimeoutError:
            raise
        except RateLimitError as exc:
            last_exc = exc
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)

    if last_exc and not images:
        raise last_exc

    return images

def ask_model(history_messages: list[dict], user_content: list[dict], memories: list[dict] | None = None) -> str:
    messages = [{"role": "system", "content": build_memory_system_prompt(memories or [])}]
    for msg in history_messages:
        messages.append({"role": msg["role"], "content": serialize_content(msg["content"])})
    messages.append({"role": "user", "content": user_content})
    return ask_model_with_messages(messages)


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

    model = (model_name or settings.openai_model).strip()
    candidates = []
    direct_identity = _extract_explicit_identity_memory(user_text)
    if direct_identity:
        candidates.append(direct_identity)

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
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

    model = (model_name or settings.openai_model).strip()
    system_prompt = (
        "你是对话标题生成器。请根据首轮问答生成一个简洁、具体的中文标题。"
        "要求：仅输出标题本身，不要引号和解释；避免口头词；长度不超过 18 个中文字符。"
    )
    user_prompt = (
        f"用户首问：{user_text[:300]}\n"
        f"助手首答：{assistant_text[:600]}\n"
        "请输出标题："
    )
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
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
