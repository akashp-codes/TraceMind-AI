import json
import os
from pathlib import Path
from threading import Lock

from app.schemas.log_upload import (
    FieldMapping,
    MappingPresetCreate,
    MappingPresetResponse,
)
from app.services.parser_exceptions import LogParserError
from app.services.txt_parser import compile_custom_regex


class MappingRegistry:
    """Thread-safe registry for reusable custom field mappings and regex presets."""

    def __init__(self, storage_path: Path | None = None) -> None:
        self._lock = Lock()
        self._presets: dict[str, MappingPresetResponse] = {}
        self._storage_path = storage_path
        if self._storage_path and self._storage_path.exists():
            self._load_from_disk()

    def _load_from_disk(self) -> None:
        if not self._storage_path:
            return
        try:
            raw = json.loads(self._storage_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for name, payload in raw.items():
                    self._presets[name] = MappingPresetResponse.model_validate(payload)
        except Exception:
            # Corrupted optional cache file should not crash startup
            self._presets = {}

    def _persist_to_disk(self) -> None:
        if not self._storage_path:
            return
        self._storage_path.parent.mkdir(parents=True, exist_ok=True)
        serialized = {
            name: preset.model_dump() for name, preset in self._presets.items()
        }
        self._storage_path.write_text(
            json.dumps(serialized, indent=2), encoding="utf-8"
        )

    def save(self, preset: MappingPresetCreate) -> MappingPresetResponse:
        if preset.custom_regex is not None:
            compile_custom_regex(preset.custom_regex)

        compact_mapping = (
            preset.field_mapping.to_compact_dict() if preset.field_mapping else {}
        )
        if not compact_mapping and not preset.custom_regex:
            raise LogParserError(
                "A mapping preset must define either 'field_mapping' or 'custom_regex'."
            )

        if compact_mapping and "message" not in compact_mapping:
            raise LogParserError(
                "Preset 'field_mapping' must include a 'message' field mapping."
            )

        stored = MappingPresetResponse(
            name=preset.name,
            file_format=preset.file_format,
            field_mapping=FieldMapping(**compact_mapping) if compact_mapping else None,
            custom_regex=preset.custom_regex,
            description=preset.description,
        )

        with self._lock:
            self._presets[preset.name] = stored
            self._persist_to_disk()

        return stored

    def get(self, name: str) -> MappingPresetResponse | None:
        with self._lock:
            return self._presets.get(name)

    def list_all(self) -> list[MappingPresetResponse]:
        with self._lock:
            return list(self._presets.values())

    def delete(self, name: str) -> bool:
        with self._lock:
            existed = name in self._presets
            if existed:
                del self._presets[name]
                self._persist_to_disk()
            return existed

    def clear(self) -> None:
        with self._lock:
            self._presets.clear()
            self._persist_to_disk()


_env_store = os.getenv("TRACEMIND_MAPPING_STORE")
_default_registry = MappingRegistry(
    storage_path=Path(_env_store) if _env_store else None
)


def get_mapping_registry() -> MappingRegistry:
    """Return the shared MappingRegistry instance."""
    return _default_registry
