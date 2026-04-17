"""abstract base class for all creator-ops workflows."""

from __future__ import annotations

import abc
from typing import Any

from .client import MCPClient
from .errors import MCPToolError, WorkflowValidationError
from .logger import StructuredLogger
from .reporter import ReportGenerator
from .types import Action, WorkflowResult


# tools that mutate state
WRITE_PREFIXES = (
    "roblox_create_",
    "roblox_set_",
    "roblox_delete_",
    "roblox_update_",
    "roblox_increment_",
    "roblox_restart_",
    "roblox_publish_",
    "roblox_execute_",
    "roblox_flush_",
    "roblox_upload_",
    "roblox_archive_",
    "roblox_restore_",
    "roblox_rollback_",
    "roblox_replace_",
    "roblox_accept_",
    "roblox_decline_",
    "roblox_send_",
    "roblox_memory_store_queue_add",
    "roblox_memory_store_queue_discard",
)


class BaseWorkflow(abc.ABC):
    """abstract base for all workflows. provides lifecycle, dry-run, pagination."""

    def __init__(
        self,
        client: MCPClient,
        universe_id: str,
        place_id: str,
        logger: StructuredLogger,
        reporter: ReportGenerator,
        dry_run: bool = False,
    ):
        self.client = client
        self.universe_id = universe_id
        self.place_id = place_id
        self.logger = logger
        self.reporter = reporter
        self.dry_run = dry_run

    @property
    @abc.abstractmethod
    def name(self) -> str:
        """human-readable workflow name."""
        ...

    @abc.abstractmethod
    def required_tools(self) -> list[str]:
        """tools this workflow needs. checked against server on startup."""
        ...

    @abc.abstractmethod
    async def validate(self) -> list[str]:
        """pre-flight checks. return list of error strings (empty = ok)."""
        ...

    @abc.abstractmethod
    async def execute(self) -> WorkflowResult:
        """main workflow logic."""
        ...

    async def run(self) -> None:
        """full lifecycle: check tools -> validate -> execute -> report."""
        self.logger.log_event(f"workflow_start", {"workflow": self.name, "dry_run": self.dry_run})

        # check required tools
        missing = [t for t in self.required_tools() if not self.client.has_tool(t)]
        if missing:
            self.logger.log_warning(f"missing tools (workflow may be limited): {missing}")

        # validate
        errors = await self.validate()
        if errors:
            self.logger.log_error(f"validation failed: {errors}")
            result = WorkflowResult(
                workflow_name=self.name,
                status="failed",
                summary=f"Validation failed: {'; '.join(errors)}",
            )
            self._write_report(result)
            raise WorkflowValidationError(errors)

        # execute
        result = await self.execute()
        self.logger.log_event("workflow_complete", {"status": result.status})

        # report
        self._write_report(result)

    def _write_report(self, result: WorkflowResult) -> None:
        report_path, log_path = self.reporter.generate(
            result, self.logger, self.universe_id, self.place_id, self.dry_run
        )
        self.logger.log_event("report_written", {
            "report": str(report_path),
            "action_log": str(log_path),
        })

    async def call(self, tool_name: str, **kwargs: Any) -> dict[str, Any]:
        """convenience wrapper. in dry-run, writes are logged but not executed."""
        if self.dry_run and self.is_write_operation(tool_name):
            self.logger.log_event(
                "dry_run_skip",
                {"tool": tool_name, "args": kwargs},
            )
            return {"_dry_run": True, "tool": tool_name, "args": kwargs}
        return await self.client.call_tool_json(tool_name, kwargs)

    async def call_raw(self, tool_name: str, **kwargs: Any) -> str:
        """call a tool and return raw text (for non-JSON responses)."""
        if self.dry_run and self.is_write_operation(tool_name):
            self.logger.log_event("dry_run_skip", {"tool": tool_name})
            return "(dry run)"
        result = await self.client.call_tool(tool_name, kwargs)
        if result.is_error:
            raise MCPToolError(tool_name, result.error_message or "unknown", False)
        return result.raw_text

    async def call_safe(self, tool_name: str, **kwargs: Any) -> dict[str, Any] | None:
        """call a tool, return None on error instead of raising."""
        try:
            return await self.call(tool_name, **kwargs)
        except MCPToolError:
            return None

    async def paginate_all(
        self,
        tool_name: str,
        base_args: dict[str, Any],
        items_key: str,
        max_pages: int = 20,
    ) -> list[dict[str, Any]]:
        """auto-paginate through all pages. returns concatenated items."""
        all_items: list[dict[str, Any]] = []
        page_token: str | None = None

        for _ in range(max_pages):
            args = {**base_args}
            if page_token:
                args["page_token"] = page_token

            data = await self.call(tool_name, **args)
            if data is None or data.get("_dry_run"):
                break

            items = data.get(items_key, [])
            all_items.extend(items)

            page_token = data.get("nextPageToken")
            if not page_token:
                break

        return all_items

    @staticmethod
    def is_write_operation(tool_name: str) -> bool:
        """returns True for tools that mutate state."""
        return tool_name.startswith(WRITE_PREFIXES)
