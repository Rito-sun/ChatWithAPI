from typing import Literal

from pydantic import BaseModel, Field


class ContentPart(BaseModel):
    type: Literal["text", "image_url", "input_audio", "image"]
    text: str | None = None
    image_url: dict | None = None
    input_audio: dict | None = None
    image: dict | None = None


class ChatMessage(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str | list[ContentPart]


class ConversationSummary(BaseModel):
    id: str
    title: str
    updated_at: str


class CreateConversationReq(BaseModel):
    title: str | None = None


class CreateConversationResp(BaseModel):
    id: str


class UpdateConversationReq(BaseModel):
    title: str


class SendMessageReq(BaseModel):
    content: str
    attachments: list[dict] = Field(default_factory=list)
    user_id: str = "default"


class GenerateImageReq(BaseModel):
    prompt: str
    user_id: str = "default"
    size: Literal["1024x1024", "1024x1792", "1792x1024"] = "1024x1024"
    quality: Literal["standard", "hd"] = "standard"
    style: Literal["vivid", "natural"] = "vivid"
    n: int = Field(default=1, ge=1, le=4)
    attachments: list[dict] = Field(default_factory=list)


class DebugInfo(BaseModel):
    prompt_budget_tokens: int
    estimated_prompt_tokens: int
    trigger_tokens: int
    used_recent_messages: int
    total_history_messages: int
    summary_triggered: bool
    summary_updated: bool


class SendMessageResp(BaseModel):
    assistant_message: ChatMessage
    debug_info: DebugInfo | None = None


class ConversationDetailResp(BaseModel):
    id: str
    title: str
    updated_at: str
    messages: list[ChatMessage]


class MemoryItem(BaseModel):
    id: str
    user_id: str
    key: str
    value: str
    kind: Literal["preference", "fact", "instruction"]
    confidence: float
    created_at: str
    updated_at: str
    last_used_at: str | None = None


class CreateMemoryReq(BaseModel):
    user_id: str = "default"
    key: str
    value: str
    kind: Literal["preference", "fact", "instruction"] = "fact"
    confidence: float = 0.8


class UpdateMemoryReq(BaseModel):
    key: str | None = None
    value: str | None = None
    kind: Literal["preference", "fact", "instruction"] | None = None
    confidence: float | None = None
