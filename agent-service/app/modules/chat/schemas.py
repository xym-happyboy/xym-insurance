from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class ChatRequest(BaseModel):
    """对话请求：普通消息或方案确认结果，二选一。"""

    thread_id: UUID
    message: str | None = Field(default=None, min_length=1)
    decision: dict[str, Any] | None = None

    @model_validator(mode="after")
    def validate_payload(self) -> "ChatRequest":
        if self.decision is not None:
            if not isinstance(self.decision.get("action"), str):
                raise ValueError("decision.action 必须为字符串")
            return self

        message = (self.message or "").strip()
        if not message:
            raise ValueError("message 和 decision 必须提供一个")
        self.message = message
        return self
