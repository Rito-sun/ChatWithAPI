import time
from base64 import b64decode, b64encode
from io import BytesIO

from openai import APITimeoutError, OpenAI, RateLimitError

from .config import settings


client = OpenAI(api_key=settings.openai_api_key, base_url=settings.openai_base_url)
image_client = OpenAI(api_key=settings.openai_image_api_key, base_url=settings.openai_image_base_url)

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


def create_chat_completion(messages: list[dict], model_name: str | None = None, **kwargs):
    model = (model_name or settings.openai_model).strip()
    normalized_messages = [_normalize_chat_message(msg) for msg in messages]
    return client.chat.completions.create(
        model=model,
        messages=normalized_messages,
        **kwargs,
    )


def _normalize_chat_message(message: dict):
    if not isinstance(message, dict):
        return message
    normalized = dict(message)
    normalized["content"] = _normalize_chat_content(normalized.get("content"))
    return normalized


def _normalize_chat_content(content):
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return content

    text_parts = []
    for item in content:
        if not isinstance(item, dict):
            return content
        if item.get("type") != "text":
            return content
        text_parts.append(str(item.get("text", "")))

    return "\n".join(part for part in text_parts if part)


def ask_model_with_messages(messages: list[dict], model_name: str | None = None) -> str:
    resp = create_chat_completion(messages=messages, model_name=model_name)
    return resp.choices[0].message.content or ""


def stream_model_with_messages(messages: list[dict], model_name: str | None = None):
    stream = create_chat_completion(messages=messages, model_name=model_name, stream=True)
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
