"""report generator: markdown reports + JSON action logs."""

from __future__ import annotations

import json
import pathlib
from datetime import datetime, timezone
from typing import Any

from .logger import StructuredLogger
from .types import WorkflowResult


class ReportGenerator:
    """generates markdown reports and JSON action logs from workflow results."""

    def __init__(self, output_dir: pathlib.Path, workflow_name: str):
        self._output_dir = output_dir
        self._workflow_name = workflow_name

    def generate(
        self,
        result: WorkflowResult,
        logger: StructuredLogger,
        universe_id: str,
        place_id: str,
        dry_run: bool,
    ) -> tuple[pathlib.Path, pathlib.Path]:
        """write report.md and actions.json. returns their paths."""
        self._output_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        base = f"{self._workflow_name}_{ts}"

        report_path = self._output_dir / f"{base}_REPORT.md"
        log_path = self._output_dir / f"{base}_actions.json"

        report_path.write_text(self._render_markdown(result, logger, universe_id, place_id, dry_run))
        log_path.write_text(json.dumps({
            "workflow": result.workflow_name,
            "status": result.status,
            "summary": result.summary,
            "execution_stats": logger.get_summary(),
            "actions": logger.get_action_log(),
        }, indent=2, default=str))

        return report_path, log_path

    def _render_markdown(
        self,
        result: WorkflowResult,
        logger: StructuredLogger,
        universe_id: str,
        place_id: str,
        dry_run: bool,
    ) -> str:
        stats = logger.get_summary()
        lines: list[str] = []
        lines.append(f"# {result.workflow_name} Report")
        lines.append("")
        lines.append(f"**Date:** {datetime.now(timezone.utc).isoformat()}")
        lines.append(f"**Universe:** {universe_id} | **Place:** {place_id}")
        lines.append(f"**Mode:** {'Dry Run' if dry_run else 'Live'}")
        lines.append(f"**Status:** {result.status}")
        lines.append("")

        # summary
        lines.append("## Summary")
        lines.append("")
        lines.append(result.summary)
        lines.append("")

        # actions taken
        if result.actions_taken:
            lines.append("## Actions Taken")
            lines.append("")
            lines.append("| # | Action | Tool | Result |")
            lines.append("|---|--------|------|--------|")
            for i, action in enumerate(result.actions_taken, 1):
                dry = " (dry run)" if action.was_dry_run else ""
                lines.append(f"| {i} | {action.description} | `{action.tool_name}` | {action.result_summary}{dry} |")
            lines.append("")

        # findings
        if result.findings:
            lines.append("## Findings")
            lines.append("")
            for severity in ["critical", "warning", "info"]:
                items = [f for f in result.findings if f.severity == severity]
                if items:
                    lines.append(f"### {severity.title()}")
                    lines.append("")
                    for f in items:
                        resource = f" ({f.resource})" if f.resource else ""
                        lines.append(f"- **{f.category}**: {f.message}{resource}")
                    lines.append("")

        # api gaps
        if result.gaps_encountered:
            lines.append("## API Gaps Encountered")
            lines.append("")
            lines.append("| Gap | Impact | Workaround | Tools Used | Ideal API |")
            lines.append("|-----|--------|------------|------------|-----------|")
            for gap in result.gaps_encountered:
                lines.append(
                    f"| {gap.gap_name} | {gap.impact} | "
                    f"{gap.workaround_used or 'None'} | "
                    f"{gap.tools_used_as_workaround} | "
                    f"{gap.ideal_api} |"
                )
            lines.append("")

        # recommendations
        if result.recommendations:
            lines.append("## Recommendations")
            lines.append("")
            for i, rec in enumerate(result.recommendations, 1):
                lines.append(f"{i}. {rec}")
            lines.append("")

        # execution stats
        lines.append("## Execution Stats")
        lines.append("")
        lines.append(f"- **Total MCP calls:** {stats['total_calls']}")
        lines.append(f"- **Total duration:** {stats['total_duration_ms']/1000:.1f}s")
        lines.append(f"- **Wall clock:** {stats['elapsed_seconds']:.1f}s")
        lines.append(f"- **Errors:** {stats['error_count']} | **Retries:** {stats['retry_count']}")
        if stats.get("tools_used"):
            lines.append(f"- **Unique tools used:** {len(stats['tools_used'])}")
        lines.append("")

        return "\n".join(lines)
