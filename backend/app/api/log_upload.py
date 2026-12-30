
import json
import re
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.auth import get_current_user, get_owned_application
from app.db.dependencies import get_db
from app.models.log import Log
from app.models.user import User
from app.schemas.log_upload import (
    FieldMapping,
    LogParsePreviewResponse,
    LogUploadReport,
    MappingPresetCreate,
    MappingPresetResponse,
    NormalizedLogRecord,
)
from app.services.error_grouping import group_log
from app.services.log_normalizer import FIELD_ALIASES, normalize_environment
from app.services.log_parser import parse_log_file
from app.services.mapping_registry import MappingRegistry, get_mapping_registry
from app.services.parser_exceptions import AmbiguousMappingError, LogParserError
from app.services.txt_parser import TXT_PATTERNS


router = APIRouter(prefix="/api/logs", tags=["Logs"])

MAX_FILE_SIZE = 2 * 1024 * 1024  # 2 MB
_PRESET_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]{1,100}$")


def _parse_field_mapping_json(
    raw_mapping: str | None,
) -> dict[str, str] | None:
    if raw_mapping is None or not raw_mapping.strip():
        return None

    try:
        loaded = json.loads(raw_mapping)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid field_mapping JSON: {exc.args[0]}",
        ) from exc

    if not isinstance(loaded, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "field_mapping must be a JSON object mapping "
                "canonical fields to source keys."
            ),
        )

    try:
        validated = FieldMapping.model_validate(loaded)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid field_mapping configuration.",
        ) from exc

    compact = validated.to_compact_dict()
    return compact or None


async def _read_validated_upload(file: UploadFile) -> str:
    content = await file.read(MAX_FILE_SIZE + 1)

    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="File size exceeds the 2 MB limit.",
        )

    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    try:
        return content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File must use UTF-8 encoding.",
        ) from exc


def _run_parser_safely(
    *,
    filename: str | None,
    text_content: str,
    field_mapping: dict[str, str] | None,
    custom_regex: str | None,
    mapping_name: str | None,
    registry: MappingRegistry,
) -> dict[str, Any]:
    try:
        return parse_log_file(
            filename=filename,
            content=text_content,
            field_mapping=field_mapping,
            custom_regex=custom_regex,
            mapping_name=mapping_name,
            registry=registry,
        )

    except AmbiguousMappingError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "message": str(exc),
                "available_fields": exc.available_fields,
                "requires_field_mapping": True,
            },
        ) from exc

    except LogParserError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get("/formats")
def list_supported_formats():
    """Describe supported log file formats, TXT patterns, and field aliases."""

    return {
        "max_file_size_bytes": MAX_FILE_SIZE,
        "supported_extensions": [
            ".txt",
            ".log",
            ".csv",
            ".json",
            ".jsonl",
            ".ndjson",
        ],
        "supported_formats": ["txt", "csv", "json", "jsonl"],
        "txt_patterns": [
            {
                "name": pattern.name,
                "description": pattern.description,
                "example": pattern.example,
            }
            for pattern in TXT_PATTERNS
        ],
        "field_aliases": {
            key: list(values)
            for key, values in FIELD_ALIASES.items()
        },
        "normalized_levels": [
            "TRACE",
            "DEBUG",
            "INFO",
            "WARNING",
            "ERROR",
            "CRITICAL",
        ],
    }


@router.post(
    "/mappings",
    response_model=MappingPresetResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_mapping_preset(
    preset: MappingPresetCreate,
    registry: MappingRegistry = Depends(get_mapping_registry),
    current_user: User = Depends(get_current_user),
):
    """Create or update a reusable custom field-mapping or regex preset."""

    try:
        return registry.save(preset)

    except LogParserError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get(
    "/mappings",
    response_model=list[MappingPresetResponse],
)
def list_mapping_presets(
    registry: MappingRegistry = Depends(get_mapping_registry),
    current_user: User = Depends(get_current_user),
):
    """List all saved reusable mapping presets."""

    return registry.list_all()


@router.get(
    "/mappings/{mapping_name}",
    response_model=MappingPresetResponse,
)
def get_mapping_preset(
    mapping_name: str,
    registry: MappingRegistry = Depends(get_mapping_registry),
    current_user: User = Depends(get_current_user),
):
    """Retrieve a single saved mapping preset by name."""

    preset = registry.get(mapping_name)

    if preset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Mapping preset not found.",
        )

    return preset


@router.delete("/mappings/{mapping_name}")
def delete_mapping_preset(
    mapping_name: str,
    registry: MappingRegistry = Depends(get_mapping_registry),
    current_user: User = Depends(get_current_user),
):
    """Delete a saved mapping preset by name."""

    if not registry.delete(mapping_name):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Mapping preset not found.",
        )

    return {
        "message": f"Mapping preset '{mapping_name}' deleted."
    }


@router.post(
    "/preview",
    response_model=LogParsePreviewResponse,
)
async def preview_log_file(
    file: UploadFile = File(...),
    field_mapping: str | None = Form(default=None),
    custom_regex: str | None = Form(default=None),
    mapping_name: str | None = Form(default=None),
    registry: MappingRegistry = Depends(get_mapping_registry),
    current_user: User = Depends(get_current_user),
):
    """
    Dry-run format detection and parsing without saving
    records to the database.
    """

    parsed_mapping = _parse_field_mapping_json(field_mapping)

    text_content = await _read_validated_upload(file)

    result = _run_parser_safely(
        filename=file.filename,
        text_content=text_content,
        field_mapping=parsed_mapping,
        custom_regex=custom_regex,
        mapping_name=mapping_name,
        registry=registry,
    )

    valid_count = result["successfully_parsed_records"]
    invalid_count = result["invalid_records"]

    if valid_count == 0:
        parse_status = "failed"
        message = "No valid log entries found in the file."

    elif invalid_count > 0:
        parse_status = "partial_success"
        message = (
            f"Preview parsed {valid_count} valid records and "
            f"{invalid_count} invalid records."
        )

    else:
        parse_status = "success"
        message = "Log file preview parsed successfully."

    return LogParsePreviewResponse(
        status=parse_status,
        message=message,
        filename=result["filename"],
        detected_format=result["detected_format"],
        detected_patterns=result["detected_patterns"],
        pattern_distribution=result["pattern_distribution"],
        total_records=result["total_records"],
        successfully_parsed_records=valid_count,
        complete_records=result["complete_records"],
        partially_parsed_records=result["partially_parsed_records"],
        invalid_records=invalid_count,
        parsing_errors=result["parsing_errors"],
        detected_pattern_or_mapping=result[
            "detected_pattern_or_mapping"
        ],
        sample_records=[
            NormalizedLogRecord(**rec)
            for rec in result["valid_records"][:10]
        ],
    )


@router.post(
    "/upload/{application_id}",
    response_model=LogUploadReport,
)
async def upload_log_file(
    application_id: int,
    file: UploadFile = File(...),
    field_mapping: str | None = Form(default=None),
    custom_regex: str | None = Form(default=None),
    mapping_name: str | None = Form(default=None),
    save_mapping_as: str | None = Form(default=None),
    environment: str | None = Form(default=None),
    db: Session = Depends(get_db),
    registry: MappingRegistry = Depends(get_mapping_registry),
    current_user: User = Depends(get_current_user),
):
    """
    Upload, auto-detect, normalize, validate, persist,
    and automatically group application error logs.
    """
    # Verify ownership before reading or processing file contents.
    get_owned_application(db, application_id, current_user.id)

    resolved_environment, env_error = normalize_environment(environment)
    if env_error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=env_error,
        )

    parsed_mapping = _parse_field_mapping_json(field_mapping)

    if save_mapping_as is not None:
        save_mapping_as = save_mapping_as.strip()

        if (
            not save_mapping_as
            or not _PRESET_NAME_RE.match(save_mapping_as)
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "save_mapping_as must contain 1-100 letters, "
                    "numbers, '-' or '_'."
                ),
            )

        if not parsed_mapping and not custom_regex:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "save_mapping_as requires field_mapping "
                    "or custom_regex to be provided."
                ),
            )

    text_content = await _read_validated_upload(file)

    result = _run_parser_safely(
        filename=file.filename,
        text_content=text_content,
        field_mapping=parsed_mapping,
        custom_regex=custom_regex,
        mapping_name=mapping_name,
        registry=registry,
    )

    if not result["valid_records"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "status": "failed",
                "message": "No valid log entries found in the file.",
                "filename": result["filename"],
                "detected_format": result["detected_format"],
                "detected_patterns": result["detected_patterns"],
                "pattern_distribution": result["pattern_distribution"],
                "total_records": result["total_records"],
                "invalid_records": result["invalid_records"],
                "parsing_errors": [
                    err.model_dump()
                    for err in result["parsing_errors"]
                ],
                "detected_pattern_or_mapping": result[
                    "detected_pattern_or_mapping"
                ].model_dump(),
            },
        )

    # Save all valid log records first.
    try:
        new_logs = [
            Log(
                application_id=application_id,
                environment=resolved_environment,
                **log_data,
            )
            for log_data in result["valid_records"]
        ]

        db.add_all(new_logs)
        db.commit()

        # Refresh records so database-generated fields are available.
        for log in new_logs:
            db.refresh(log)

    except Exception as exc:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to save uploaded logs.",
        ) from exc

    # Automatically group ERROR and CRITICAL logs.
    try:
        for log in new_logs:
            group_log(db, log)

    except Exception as exc:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                "Logs were saved, but automatic error grouping failed."
            ),
        ) from exc

    if save_mapping_as:
        try:
            registry.save(
                MappingPresetCreate(
                    name=save_mapping_as,
                    file_format=result["detected_format"],
                    field_mapping=(
                        FieldMapping(**parsed_mapping)
                        if parsed_mapping
                        else None
                    ),
                    custom_regex=custom_regex,
                )
            )

        except LogParserError:
            pass

    saved_count = len(result["valid_records"])
    invalid_count = result["invalid_records"]

    if invalid_count > 0:
        upload_status = "partial_success"
        message = (
            f"Log file partially processed: {saved_count} "
            f"valid records saved, {invalid_count} "
            f"invalid records reported."
        )

    else:
        upload_status = "success"
        message = "Log file processed successfully."

    return LogUploadReport(
        status=upload_status,
        message=message,
        application_id=application_id,
        filename=result["filename"],
        environment=resolved_environment,
        detected_format=result["detected_format"],
        detected_patterns=result["detected_patterns"],
        pattern_distribution=result["pattern_distribution"],
        total_records=result["total_records"],
        successfully_parsed_records=saved_count,
        complete_records=result["complete_records"],
        partially_parsed_records=result["partially_parsed_records"],
        invalid_records=invalid_count,
        saved_records=saved_count,
        parsing_errors=result["parsing_errors"],
        detected_pattern_or_mapping=result[
            "detected_pattern_or_mapping"
        ],
        total_lines=result["total_lines"],
        successful_lines=result["successful_lines"],
        invalid_lines=result["invalid_lines"],
    )
