"""error classification and retry logic for MCP tool calls.

error patterns match the exact strings from the MCP server's
api-client.ts handleApiError function (lines 55-90).
"""

from __future__ import annotations

import enum
import random


class ErrorClass(enum.Enum):
    RETRYABLE = "retryable"
    FATAL = "fatal"
    UNKNOWN = "unknown"


# patterns from api-client.ts handleApiError
RETRYABLE_PATTERNS = [
    "Rate limit exceeded",
    "server error (500)",
    "server error (502)",
    "server error (503)",
    "Request timed out",
    "Cannot reach Roblox API",
]

FATAL_PATTERNS = [
    "Authentication failed",
    "Permission denied",
    "Bad request",
]

MAX_RETRIES = 3
MAX_BACKOFF_SECONDS = 16.0


def classify_error(error_text: str) -> ErrorClass:
    """classify an MCP error response as retryable or fatal."""
    for pattern in RETRYABLE_PATTERNS:
        if pattern in error_text:
            return ErrorClass.RETRYABLE
    for pattern in FATAL_PATTERNS:
        if pattern in error_text:
            return ErrorClass.FATAL
    return ErrorClass.UNKNOWN


def get_backoff_seconds(retry_count: int) -> float:
    """exponential backoff: 1s, 2s, 4s, 8s, 16s max. 10% jitter."""
    base = min(2 ** retry_count, MAX_BACKOFF_SECONDS)
    jitter = base * 0.1 * random.random()
    return base + jitter


class MCPToolError(Exception):
    """raised when an MCP tool returns an error response."""
    def __init__(self, tool_name: str, message: str, is_retryable: bool):
        self.tool_name = tool_name
        self.is_retryable = is_retryable
        super().__init__(f"{tool_name}: {message}")


class WorkflowValidationError(Exception):
    """raised when pre-flight validation fails."""
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__(f"validation failed: {'; '.join(errors)}")
