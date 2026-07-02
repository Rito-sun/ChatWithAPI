from base64 import b64encode
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
import re
from xml.sax.saxutils import escape as xml_escape
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image, ImageDraw, ImageFont

from ..llm_client import create_chat_completion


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
    match = re.search(r"(?:生成|写|制作|整理|导出|输出)(.+?)(?:并且|并|，|,|。|$)", source)
    if match:
        candidate = match.group(1).strip()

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

    if re.search(r"(什么格式|什么语言|啥格式|啥语言|是什么意思|是什么)\??$", cleaned):
        return False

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
    if "<html" in lower_raw or "<!doctype html" in lower_raw:
        return _build_file_text_attachment(filename_base, raw, "html", "text/html")

    title = xml_escape(_safe_filename_base(filename_base))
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
    title_height = max(
        34,
        draw.textbbox((0, 0), "标题", font=title_font)[3]
        - draw.textbbox((0, 0), "标题", font=title_font)[1]
        + 18,
    )

    pages = []
    page = Image.new("RGB", (page_width, page_height), "white")
    draw = ImageDraw.Draw(page)
    y = margin_y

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


def synthesize_file_body(
    user_text: str,
    assistant_text: str,
    file_format: str,
    model_name: str | None = None,
) -> str:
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
    resp = create_chat_completion(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        model_name=model_name,
        temperature=0,
    )
    return (resp.choices[0].message.content or "").strip()


def build_assistant_content(user_text: str, assistant_text: str, model_name: str | None = None):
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
