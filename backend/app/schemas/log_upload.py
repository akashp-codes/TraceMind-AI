from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class FieldMapping(BaseModel):
    """Maps canonical log fields to custom column/key names."""

    timestamp: str | None = Field(default=None, max_length=150)
    level: str | None = Field(default=None, max_length=150)
    source: str | None = Field(default=None, max_length=150)
    message: str | None = Field(default=None, max_length=150)

    def to_compact_dict(self) -> dict[str, str]:
        return {
            key: value.strip()
            for key, value in self.model_dump().items()
            if isinstance(value, str) and value.strip()
        }


class NormalizedLogRecord(BaseModel):
    """Canonical log record produced by all parser implementations."""

    timestamp: datetime | None = None
    level: str | None = None
    source: str | None = None
    message: str


class ParsingErrorDetail(BaseModel):
    """Structured error entry for an invalid log line or record."""

    line_number: int | None = None
    record_number: int
    reason: str
    raw_preview: str | None = None


class DetectedMappingInfo(BaseModel):
    """Metadata describing how records were extracted and mapped."""

    pattern_name: str | None = None
    pattern_description: str | None = None
    detected_patterns: list[str] = Field(default_factory=list)
    pattern_distribution: dict[str, int] = Field(default_factory=dict)
    field_mapping: dict[str, str] | None = None
    available_fields: list[str] | None = None
    custom_regex_used: bool = False
    mapping_preset_used: str | None = None


class LogUploadReport(BaseModel):
    """Validation and ingestion report returned after processing a log upload."""

    status: Literal["success", "partial_success", "failed"]
    message: str
    application_id: int
    filename: str
    environment: str = "unknown"
    detected_format: str
    detected_patterns: list[str] = Field(default_factory=list)
    pattern_distribution: dict[str, int] = Field(default_factory=dict)
    total_records: int
    successfully_parsed_records: int
    complete_records: int
    partially_parsed_records: int
    invalid_records: int
    saved_records: int
    parsing_errors: list[ParsingErrorDetail]
    detected_pattern_or_mapping: DetectedMappingInfo
    # Backward-compatible fields preserved from initial TXT uploader
    total_lines: int
    successful_lines: int
    invalid_lines: list[int]


class LogParsePreviewResponse(BaseModel):
    """Dry-run parsing and format detection report without database persistence."""

    status: Literal["success", "partial_success", "failed"]
    message: str
    filename: str
    detected_format: str
    detected_patterns: list[str] = Field(default_factory=list)
    pattern_distribution: dict[str, int] = Field(default_factory=dict)
    total_records: int
    successfully_parsed_records: int
    complete_records: int
    partially_parsed_records: int
    invalid_records: int
    parsing_errors: list[ParsingErrorDetail]
    detected_pattern_or_mapping: DetectedMappingInfo
    sample_records: list[NormalizedLogRecord]


class MappingPresetCreate(BaseModel):
    """Request schema to save a reusable custom mapping or regex preset."""

    name: str = Field(
        min_length=1,
        max_length=100,
        pattern=r"^[a-zA-Z0-9_-]+$",
        description="Unique preset identifier using letters, numbers, '-' or '_'.",
    )
    file_format: Literal["txt", "csv", "json", "jsonl"] | None = None
    field_mapping: FieldMapping | None = None
    custom_regex: str | None = Field(default=None, max_length=1000)
    description: str | None = Field(default=None, max_length=300)


class MappingPresetResponse(BaseModel):
    """Response schema representing a stored reusable mapping preset."""

    name: str
    file_format: str | None = None
    field_mapping: FieldMapping | None = None
    custom_regex: str | None = None
    description: str | None = None
