class LogParserError(Exception):
    """Base exception for safe, user-facing log parsing errors."""


class EmptyFileError(LogParserError):
    """Raised when an uploaded file has no non-whitespace content."""


class UnsupportedFormatError(LogParserError):
    """Raised when a file extension or content format is not supported."""


class FormatDetectionError(LogParserError):
    """Raised when the log structure cannot be recognized."""


class AmbiguousMappingError(LogParserError):
    """Raised when field/column auto-detection is ambiguous or incomplete."""

    def __init__(self, message: str, available_fields: list[str] | None = None):
        super().__init__(message)
        self.available_fields = available_fields or []


class CustomRegexError(LogParserError):
    """Raised when a user-supplied regex is invalid or lacks required groups."""


class UnsafeContentError(LogParserError):
    """Raised when content violates safety guards (binary bytes, excessive JSON nesting)."""
