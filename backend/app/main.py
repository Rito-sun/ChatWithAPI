from pathlib import Path
import json
import re
import sys
import time
from base64 import b64encode
from datetime import datetime, timezone
from io import BytesIO
from xml.sax.saxutils import escape as xml_escape
from zipfile import ZIP_DEFLATED, ZipFile
from PIL import Image, ImageDraw, ImageFont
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
    synthesize_file_body,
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


def _safe_filename_base(text: str, fallback: str = "生成结果") -> str:
    cleaned = " ".join((text or "").split()).strip()
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", cleaned)
    cleaned = cleaned.strip(" ._")
    if not cleaned:
        return fallback
    return cleaned[:40].rstrip(" ._") or fallback


def _extract_file_topic(text: str) -> str:
    source = " ".join((text or "").split()).strip()
    if not source:
        return "生成结果"

    candidate = source
    m = re.search(r"(?:生成|写|制作|整理|导出|输出)(.+?)(?:并且|并|，|,|。|$)", source)
    if m:
        candidate = m.group(1).strip()

    candidate = re.sub(
        r"(帮我|请|麻烦|生成|制作|写|导出|输出|整理|提供|给我|发我|发给我|保存为|保存成|以文件的形式|以.*?形式|文件|文档|格式|返回|一份|一个)",
        " ",
        candidate,
    )
    candidate = re.sub(r"[，,。.!?；;:：]+", " ", candidate)
    candidate = re.sub(r"\s+", " ", candidate).strip()

    plain = candidate.lower()
    if (not candidate) or plain in {"docx", "txt", "pdf", "html", "markdown", "md", "word"}:
        return "生成结果"
    return candidate


def _looks_like_code_sample(text: str) -> bool:
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return False
    if "```" in text:
        return True

    lines = [line.rstrip() for line in (text or "").splitlines() if line.strip()]
    if len(lines) >= 8:
        return True

    codeish = 0
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if re.match(r"^\s{4,}", line) or re.match(r"^\t", line):
            codeish += 1
            continue
        if re.search(r"[{}();=<>\[\]]", s):
            codeish += 1
            continue
        if re.search(
            r"\b(?:class|def|import|from|return|const|let|var|function|public|private|package|namespace|"
            r"if|else|elif|for|while|try|catch|except|switch|case|SELECT|INSERT|UPDATE|DELETE|CREATE)\b",
            s,
            re.I,
        ):
            codeish += 1
    return codeish >= 4 or (len(lines) >= 5 and codeish >= max(2, len(lines) // 3))


def _has_explicit_file_export_intent(text: str) -> bool:
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return False
    lower = cleaned.lower()
    patterns = [
        r"(生成|导出|输出|整理成|整理为|制作成|写成|保存为|保存成|另存为|转换成|改成).{0,16}(文件|文档|word|docx|txt|markdown|md|pdf|html)",
        r"(生成|导出|输出|整理成|整理为|制作成|写成|保存为|保存成|另存为|转换成|改成).{0,16}(\.docx|\.txt|\.md|\.pdf|\.html|docx|txt|markdown|pdf|html|word)",
        r"(文件|文档).{0,12}(生成|导出|保存|输出|另存为|下载)",
        r"(下载).{0,16}(文件|文档|word|docx|txt|markdown|md|pdf|html)",
    ]
    return any(re.search(pattern, lower, re.I) for pattern in patterns)


def _has_file_intent(text: str) -> bool:
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return False
    lower = cleaned.lower()
    has_file_term = any(term in cleaned for term in ("文件", "文档", ".docx", ".txt", ".md", ".pdf", ".html")) or any(
        term in lower for term in ("word", "docx", "txt", "markdown", "pdf", "html")
    )
    if not has_file_term:
        return False

    # Avoid false positives such as: "这内容是什么格式/语言"
    if re.search(r"(什么格式|什么语言|啥格式|啥语言|是什么意思|是什么)\??$", cleaned):
        return False

    # Code review / debugging requests should stay in normal chat unless the user
    # explicitly asks to export the result into a file.
    if _looks_like_code_sample(text) and not _has_explicit_file_export_intent(text):
        return False

    export_like_patterns = [
        r"(生成|导出|输出|整理成|整理为|制作成|写成|保存为|保存成|另存为|转换成|改成).{0,20}(文件|文档|下载|word|docx|txt|markdown|md|pdf|html)",
        r"(给我|发我|发给我|提供).{0,20}(文件|文档|word|docx|txt|markdown|md|pdf|html)",
        r"(保存为|保存成|导出为|输出为|整理成|整理为|转换成|改成).{0,12}(\.docx|\.txt|\.md|\.pdf|\.html|docx|txt|markdown|pdf|html|word)",
    ]
    return any(re.search(pattern, lower, re.I) for pattern in export_like_patterns)


def _normalize_generated_file_text(text: str, preserve_markdown: bool = False) -> str:
    raw = (text or "").strip()
    if not raw:
        return ""

    fence_match = re.findall(r"```(?:[\w+-]+)?\s*(.*?)\s*```", raw, re.S)
    if fence_match:
        outside = re.sub(r"```(?:[\w+-]+)?\s*.*?\s*```", "\n", raw, flags=re.S)
        fence_text = max(fence_match, key=len).strip()
        fence_has_rtf = any("{\\rtf" in block.lower() or "\\par" in block.lower() for block in fence_match)
        outside_score = len(re.sub(r"\s+", "", outside))
        fence_score = len(re.sub(r"\s+", "", fence_text))
        if fence_has_rtf and outside_score > 0:
            raw = outside
        elif fence_score > outside_score * 1.5:
            raw = fence_text
        else:
            raw = outside

    lower = raw.lower()
    if "{\\rtf" in lower:
        rtf_start = lower.find("{\\rtf")
        if rtf_start >= 0:
            raw = raw[rtf_start:]
        raw = raw.replace("\r\n", "\n").replace("\r", "\n")
        raw = raw.replace("\\par", "\n").replace("\\line", "\n").replace("\\tab", "\t")
        raw = raw.replace("\\{", "{").replace("\\}", "}").replace("\\\\", "\\")
        raw = re.sub(r"\\'[0-9a-fA-F]{2}", "", raw)
        raw = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", raw)
        raw = raw.replace("{", "").replace("}", "")

    lines = raw.splitlines()
    content_start = 0
    for idx, line in enumerate(lines):
        s = line.strip()
        if not s:
            continue
        if re.match(r"^#{1,6}\s*", s):
            content_start = idx
            break
        if re.match(r"^\d+[\.、]\s*", s):
            content_start = idx
            break
        if ("诗" in s and ("首" in s or "篇" in s)) or ("词" in s and ("首" in s or "篇" in s)):
            content_start = idx
            break
    lines = lines[content_start:]

    cleaned_lines = []
    skip_line_re = re.compile(
        r"(可以[，。]|下面给你|请复制|另存为|如果你愿意|你只要|然后用|Word|RTF|文档内容|直接使用|保存为|保存成|生成结果说明)"
    )
    stop_line_re = re.compile(r"(如果你愿意|如果需要|我还可以|还可以继续|要不要我|如需进一步)")
    for line in lines:
        line = line.strip()
        if not line:
            cleaned_lines.append("")
            continue
        if stop_line_re.search(line):
            break
        if re.fullmatch(r"[`\-_]{3,}", line):
            continue
        if line.startswith("```"):
            continue
        line = line.replace("\\par", "\n").replace("\\line", "\n").replace("\\tab", "\t")
        line = line.replace("\\{", "{").replace("\\}", "}").replace("\\\\", "\\")
        line = re.sub(r"\\'[0-9a-fA-F]{2}", "", line)
        line = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", line)
        line = line.replace("{", "").replace("}", "")
        if skip_line_re.search(line):
            continue
        line = line.replace("**", "").replace("__", "").replace("`", "")
        if not preserve_markdown:
            line = re.sub(r"^\s*#+\s*", "", line)
        line = re.sub(r"^[*>-]\s*", "", line)
        line = re.sub(r"\s+", " ", line).strip()
        if not re.search(r"[\u4e00-\u9fff]", line) and re.fullmatch(r"[A-Za-z0-9 .,_;:-]+", line):
            continue
        if line:
            cleaned_lines.append(line)

    raw = "\n".join(cleaned_lines)
    raw = re.sub(r"\n{3,}", "\n\n", raw)
    raw = re.sub(r"[ \t]+\n", "\n", raw)
    raw = raw.strip()

    return raw


def _detect_requested_file_format(text: str) -> str | None:
    if not _has_file_intent(text):
        return None
    cleaned = " ".join((text or "").split())
    lower = cleaned.lower()

    if ".pdf" in lower or "pdf" in lower:
        return "pdf"
    if ".md" in lower or "markdown" in lower:
        return "md"
    if ".txt" in lower or "txt" in lower or "纯文本" in cleaned:
        return "txt"
    if ".html" in lower or "html" in lower or "网页" in cleaned:
        return "html"
    if ".docx" in lower or "docx" in lower or "word" in lower or "文档" in cleaned:
        return "docx"
    if "文件" in cleaned:
        return "docx"
    return None


def _build_docx_bytes(title: str, body_text: str) -> bytes:
    lines = (body_text or "").splitlines() or [""]
    paragraphs = []
    for line in lines:
        if not line.strip():
            paragraphs.append("<w:p/>")
        else:
            paragraphs.append(
                f'<w:p><w:r><w:t xml:space="preserve">{xml_escape(line)}</w:t></w:r></w:p>'
            )

    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    title_xml = xml_escape(title or "生成结果")
    document_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    {''.join(paragraphs)}
    <w:sectPr>
      <w:pgSz w:w="11906" w:h="16838"/>
      <w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="708" w:footer="708" w:gutter="0"/>
    </w:sectPr>
  </w:body>
</w:document>
"""
    content_types_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
  <Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>
</Types>
"""
    rels_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
  <Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>
</Relationships>
"""
    core_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <dc:title>{title_xml}</dc:title>
  <dc:creator>ChatGPT-like App</dc:creator>
  <cp:lastModifiedBy>ChatGPT-like App</cp:lastModifiedBy>
  <dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created>
  <dcterms:modified xsi:type="dcterms:W3CDTF">{now}</dcterms:modified>
</cp:coreProperties>
"""
    app_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">
  <Application>ChatGPT-like App</Application>
</Properties>
"""
    bio = BytesIO()
    with ZipFile(bio, "w", compression=ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("docProps/core.xml", core_xml)
        zf.writestr("docProps/app.xml", app_xml)
        zf.writestr("word/document.xml", document_xml)
    return bio.getvalue()


def _build_docx_attachment(filename_base: str, body_text: str) -> dict:
    safe_base = _safe_filename_base(filename_base)
    docx_name = f"{safe_base}.docx"
    docx_bytes = _build_docx_bytes(safe_base, body_text)
    return {
        "type": "file_blob",
        "name": docx_name,
        "mime": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "data": "data:application/vnd.openxmlformats-officedocument.wordprocessingml.document;base64," + b64encode(docx_bytes).decode("ascii"),
    }


def _build_file_text_attachment(filename_base: str, body_text: str, ext: str, mime: str) -> dict:
    safe_base = _safe_filename_base(filename_base)
    return {
        "type": "file_text",
        "name": f"{safe_base}.{ext}",
        "mime": mime,
        "text": body_text or "",
    }


def _build_html_attachment(filename_base: str, body_text: str) -> dict:
    raw = (body_text or "").strip()
    lower_raw = raw.lower()
    # If model already returned a full HTML document, keep it as-is.
    if "<html" in lower_raw or "<!doctype html" in lower_raw:
        return _build_file_text_attachment(filename_base, raw, "html", "text/html")

    title = xml_escape(_safe_filename_base(filename_base))
    # For HTML export, keep model-generated HTML fragment as raw markup.
    # This avoids rendering source code as plain text when model returns
    # tags like <style>/<div>/<script> without outer <html>.
    body = body_text or ""
    html_doc = (
        "<!doctype html>\n"
        "<html lang=\"zh-CN\">\n"
        "<head>\n"
        "  <meta charset=\"utf-8\" />\n"
        f"  <title>{title}</title>\n"
        "  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\" />\n"
        "  <style>body{font-family:Arial,\"Microsoft YaHei\",sans-serif;line-height:1.7;padding:24px;max-width:900px;margin:0 auto;}</style>\n"
        "</head>\n"
        "<body>\n"
        f"{body}\n"
        "</body>\n"
        "</html>\n"
    )
    return _build_file_text_attachment(filename_base, html_doc, "html", "text/html")


def _find_pdf_font_path() -> str | None:
    candidates = [
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/msyh.ttf"),
        Path("C:/Windows/Fonts/simhei.ttf"),
        Path("C:/Windows/Fonts/simsun.ttc"),
        Path("C:/Windows/Fonts/simsun.ttf"),
        Path("C:/Windows/Fonts/mingliu.ttc"),
        Path("C:/Windows/Fonts/arialuni.ttf"),
    ]
    for path in candidates:
        if path.exists():
            return str(path)

    font_dir = Path("C:/Windows/Fonts")
    if font_dir.exists():
        for pattern in ("*msyh*", "*simhei*", "*simsun*", "*mingliu*", "*noto*sans*cjk*", "*arialuni*"):
            matches = sorted(font_dir.glob(pattern))
            if matches:
                return str(matches[0])
    return None


def _load_pdf_font(size: int):
    font_path = _find_pdf_font_path()
    if font_path:
        try:
            return ImageFont.truetype(font_path, size=size)
        except Exception:
            pass
    return ImageFont.load_default()


def _wrap_pdf_text(text: str, font, max_width: int):
    probe = Image.new("RGB", (10, 10), "white")
    draw = ImageDraw.Draw(probe)
    wrapped = []
    for paragraph in (text or "").splitlines():
        if not paragraph.strip():
            wrapped.append("")
            continue

        buffer = ""
        for chunk in re.findall(r"\S+\s*|\s+", paragraph):
            trial = buffer + chunk
            bbox = draw.textbbox((0, 0), trial, font=font)
            width = bbox[2] - bbox[0]
            if width <= max_width or not buffer:
                buffer = trial
                continue

            if buffer.strip():
                wrapped.append(buffer.rstrip())
            buffer = chunk.lstrip() if chunk.isspace() else chunk
            if not buffer:
                continue

            bbox = draw.textbbox((0, 0), buffer, font=font)
            if (bbox[2] - bbox[0]) <= max_width:
                continue

            char_buf = ""
            for ch in buffer:
                trial2 = char_buf + ch
                bbox2 = draw.textbbox((0, 0), trial2, font=font)
                if (bbox2[2] - bbox2[0]) <= max_width or not char_buf:
                    char_buf = trial2
                else:
                    wrapped.append(char_buf.rstrip())
                    char_buf = ch
            buffer = char_buf

        if buffer.strip():
            wrapped.append(buffer.rstrip())
    return wrapped or [""]


def _build_pdf_bytes_simple(body_text: str) -> bytes:
    page_width = 1240
    page_height = 1754
    margin_x = 96
    margin_y = 96
    font = _load_pdf_font(24)
    title_font = _load_pdf_font(28)
    text = (body_text or "").strip()

    if not text:
        lines = ["（空白）"]
    else:
        lines = _wrap_pdf_text(text, font, page_width - margin_x * 2)

    probe = Image.new("RGB", (10, 10), "white")
    draw = ImageDraw.Draw(probe)
    sample_bbox = draw.textbbox((0, 0), "国", font=font)
    line_height = max(28, (sample_bbox[3] - sample_bbox[1]) + 14)
    title_height = max(34, draw.textbbox((0, 0), "标题", font=title_font)[3] - draw.textbbox((0, 0), "标题", font=title_font)[1] + 18)

    pages = []
    page = Image.new("RGB", (page_width, page_height), "white")
    draw = ImageDraw.Draw(page)
    y = margin_y
    current_font = font

    for line in lines:
        if line == "":
            y += line_height // 2
            continue

        if re.match(r"^#{1,6}\s*", line):
            current_font = title_font
            line = re.sub(r"^\s*#{1,6}\s*", "", line).strip()
            needed = title_height
        elif re.match(r"^\d+[\.、]\s*", line):
            current_font = title_font
            needed = title_height
        else:
            current_font = font
            needed = line_height

        if y + needed > page_height - margin_y:
            pages.append(page)
            page = Image.new("RGB", (page_width, page_height), "white")
            draw = ImageDraw.Draw(page)
            y = margin_y

        draw.text((margin_x, y), line, fill="black", font=current_font)
        y += needed

    pages.append(page)

    bio = BytesIO()
    pdf_pages = [img.convert("RGB") for img in pages]
    pdf_pages[0].save(
        bio,
        format="PDF",
        save_all=True,
        append_images=pdf_pages[1:],
        resolution=150.0,
    )
    return bio.getvalue()


def _build_pdf_attachment(filename_base: str, body_text: str) -> dict:
    safe_base = _safe_filename_base(filename_base)
    pdf_bytes = _build_pdf_bytes_simple(body_text)
    return {
        "type": "file_blob",
        "name": f"{safe_base}.pdf",
        "mime": "application/pdf",
        "data": "data:application/pdf;base64," + b64encode(pdf_bytes).decode("ascii"),
    }


def _build_assistant_content(user_text: str, assistant_text: str, model_name: str | None = None):
    fmt = _detect_requested_file_format(user_text)
    if not fmt:
        return assistant_text

    file_topic = _extract_file_topic(user_text)
    file_body = synthesize_file_body(user_text, assistant_text, fmt, model_name=model_name)
    if not file_body:
      file_body = _normalize_generated_file_text(assistant_text, preserve_markdown=(fmt == "md"))
    elif "```" in file_body or "{\\rtf" in file_body.lower():
      file_body = _normalize_generated_file_text(file_body, preserve_markdown=(fmt == "md"))
    ack = f"已生成 {fmt.upper()} 文件《{_safe_filename_base(file_topic)}》，见附件。"

    if fmt == "txt":
        attachment = _build_file_text_attachment(file_topic, file_body, "txt", "text/plain")
    elif fmt == "md":
        attachment = _build_file_text_attachment(file_topic, file_body, "md", "text/markdown")
    elif fmt == "html":
        attachment = _build_html_attachment(file_topic, file_body)
    elif fmt == "pdf":
        attachment = _build_pdf_attachment(file_topic, file_body)
    else:
        attachment = _build_docx_attachment(file_topic, file_body)

    return [
        {"type": "text", "text": ack},
        attachment,
    ]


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

    assistant_content = _build_assistant_content(req.content, assistant_text, selected_model)
    db.add_message(conversation_id, "assistant", assistant_content)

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
        assistant_message=ChatMessage(role="assistant", content=assistant_content),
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
            assistant_content = _build_assistant_content(req.content, final_text, selected_model)
            db.update_message_content(assistant_message_id, assistant_content)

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

            yield f"event: done\ndata: {json.dumps({'ok': True, 'debug_info': debug_info.model_dump(), 'assistant_message': ChatMessage(role='assistant', content=assistant_content).model_dump()}, ensure_ascii=False)}\n\n"
        except Exception as exc:
            if full:
                try:
                    db.update_message_content(assistant_message_id, "".join(full))
                except Exception:
                    pass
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
