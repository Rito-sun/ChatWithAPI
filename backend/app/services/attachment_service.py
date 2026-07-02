import re
import xml.etree.ElementTree as ET
from base64 import b64decode
from io import BytesIO
from zipfile import ZipFile


_FILE_TEXT_MAX_CHARS = 12000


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


def extract_text_from_user_content(user_content: list[dict]) -> str:
    texts = []
    for part in user_content:
        if part.get("type") == "text" and part.get("text"):
            texts.append(str(part["text"]))
    return "\n".join(texts).strip()
