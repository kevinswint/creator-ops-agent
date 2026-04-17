"""dual-output structured logger: human stderr + JSON action log."""

from __future__ import annotations

import json
import logging
import sys
import time
from datetime import datetime, timezone
from typing import Any

from .types import ToolResult


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class StructuredLogger:
    """logs tool calls to stderr (human-readable) and accumulates a JSON action log."""

    def __init__(self, workflow_name: str, verbose: bool = False):
        self.workflow_name = workflow_name
        self._action_log: list[dict[str, Any]] = []
        self._start_time = time.monotonic()

        self._logger = logging.getLogger(f"creator-ops.{workflow_name}")
        self._logger.setLevel(logging.DEBUG if verbose else logging.INFO)
        if not self._logger.handlers:
            handler = logging.StreamHandler(sys.stderr)
            handler.setFormatter(logging.Formatter("%(asctime)s [%(name)s] %(message)s", datefmt="%H:%M:%S"))
            self._logger.addHandler(handler)

    def log_tool_call(self, result: ToolResult) -> None:
        status = "ERROR" if result.is_error else "OK"
        self._logger.info(
            f"[{status}] {result.tool_name} ({result.duration_ms:.0f}ms)"
            + (f" retry={result.retry_count}" if result.retry_count > 0 else "")
            + (f" err={result.error_message}" if result.is_error else "")
        )
        self._action_log.append({
            "timestamp": result.timestamp,
            "type": "tool_call",
            "tool_name": result.tool_name,
            "arguments": result.arguments,
            "status": "error" if result.is_error else ("retried" if result.retry_count > 0 else "success"),
            "duration_ms": result.duration_ms,
            "retry_count": result.retry_count,
            "error_message": result.error_message,
        })

    def log_event(self, event: str, details: dict[str, Any] | None = None) -> None:
        self._logger.info(f"EVENT: {event}")
        self._action_log.append({
            "timestamp": _now_iso(),
            "type": "event",
            "event": event,
            "details": details,
        })

    def log_warning(self, message: str, context: dict[str, Any] | None = None) -> None:
        self._logger.warning(f"WARN: {message}")
        self._action_log.append({
            "timestamp": _now_iso(),
            "type": "warning",
            "message": message,
            "context": context,
        })

    def log_error(self, message: str, error: Exception | None = None) -> None:
        self._logger.error(f"ERROR: {message}" + (f" ({error})" if error else ""))
        self._action_log.append({
            "timestamp": _now_iso(),
            "type": "error",
            "message": message,
            "error": str(error) if error else None,
        })

    def get_action_log(self) -> list[dict[str, Any]]:
        return list(self._action_log)

    def get_summary(self) -> dict[str, Any]:
        tool_calls = [e for e in self._action_log if e["type"] == "tool_call"]
        errors = [e for e in tool_calls if e["status"] == "error"]
        retries = sum(e.get("retry_count", 0) for e in tool_calls)
        total_ms = sum(e.get("duration_ms", 0) for e in tool_calls)
        tools_used: dict[str, int] = {}
        for e in tool_calls:
            tools_used[e["tool_name"]] = tools_used.get(e["tool_name"], 0) + 1
        return {
            "total_calls": len(tool_calls),
            "total_duration_ms": total_ms,
            "error_count": len(errors),
            "retry_count": retries,
            "tools_used": tools_used,
            "elapsed_seconds": time.monotonic() - self._start_time,
        }

    def dump_action_log_json(self) -> str:
        return json.dumps(self._action_log, indent=2, default=str)
