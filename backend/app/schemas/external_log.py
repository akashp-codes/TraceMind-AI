
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.services.log_normalizer import normalize_environment


class ExternalLogCreate(BaseModel):
    timestamp: datetime | None = None
    level: str | None = Field(default=None, max_length=20)
    source: str | None = Field(default=None, max_length=255)
    message: str = Field(min_length=1)
    environment: str | None = Field(default=None, max_length=20)

    @field_validator("environment", mode="before")
    @classmethod
    def validate_environment(cls, value):
        normalized, error = normalize_environment(value)

        if error:
            raise ValueError(error)

        return normalized
