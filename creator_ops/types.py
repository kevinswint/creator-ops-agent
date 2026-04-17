"""shared data types for the creator-ops agent."""

from __future__ import annotations

import dataclasses
from typing import Any


@dataclasses.dataclass
class ToolResult:
    """result of a single MCP tool call."""
    tool_name: str
    arguments: dict[str, Any]
    raw_text: str
    parsed_json: dict[str, Any] | None
    is_error: bool
    error_message: str | None
    duration_ms: float
    timestamp: str  # ISO 8601
    retry_count: int = 0


@dataclasses.dataclass
class Finding:
    """something the workflow found worth noting."""
    severity: str  # "critical" | "warning" | "info"
    category: str  # e.g., "naming", "size", "missing_description"
    message: str
    resource: str | None = None  # e.g., "DevProduct:SpeedBoost"
    details: dict[str, Any] | None = None


@dataclasses.dataclass
class Action:
    """a write operation the workflow performed (or would perform in dry-run)."""
    tool_name: str
    description: str
    arguments: dict[str, Any]
    result_summary: str
    was_dry_run: bool = False


@dataclasses.dataclass
class APIGap:
    """an API gap encountered during the workflow."""
    gap_name: str  # e.g., "no_analytics_api"
    description: str
    workaround_used: str | None = None
    impact: str = ""  # how this affected the workflow
    ideal_api: str = ""  # what the ideal API would look like
    tools_used_as_workaround: int = 0  # how many tools the workaround required


@dataclasses.dataclass
class WorkflowResult:
    """complete output of a workflow run."""
    workflow_name: str
    status: str  # "success" | "partial" | "failed"
    summary: str
    findings: list[Finding] = dataclasses.field(default_factory=list)
    actions_taken: list[Action] = dataclasses.field(default_factory=list)
    gaps_encountered: list[APIGap] = dataclasses.field(default_factory=list)
    recommendations: list[str] = dataclasses.field(default_factory=list)
    metadata: dict[str, Any] = dataclasses.field(default_factory=dict)
