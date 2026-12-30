
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ApplicationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        trimmed = value.strip()
        if len(trimmed) < 2:
            raise ValueError("Application name must be at least 2 characters.")
        return trimmed

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None


class ApplicationResponse(BaseModel):
    id: int
    name: str
    description: str | None
    user_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ApplicationCreatedResponse(ApplicationResponse):
    api_key: str
