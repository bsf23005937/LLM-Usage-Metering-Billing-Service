from __future__ import annotations

from pydantic import BaseModel, Field


class GenerateRequest(BaseModel):
    input_tokens: int = Field(default=0, ge=0)
    cached_input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    reasoning_tokens: int = Field(default=0, ge=0)

    @property
    def ai_tokens(self) -> int:
        return (
            self.input_tokens
            + self.cached_input_tokens
            + self.output_tokens
            + self.reasoning_tokens
        )


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[dict[str, int | str]] = Field(default_factory=list)
