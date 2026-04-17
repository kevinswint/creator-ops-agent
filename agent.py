#!/usr/bin/env python3
"""creator-ops-agent CLI.

usage:
    python agent.py --workflow=health-audit --universe=10028140802 --place=74561430818448
    python agent.py --workflow=price-experiment --universe=10028140802 --place=74561430818448 --dry-run
"""

from __future__ import annotations

import argparse
import asyncio
import os
import pathlib
import sys

from creator_ops.client import MCPClient
from creator_ops.logger import StructuredLogger
from creator_ops.rate_limiter import TokenBucket
from creator_ops.reporter import ReportGenerator


def _find_server_path() -> str:
    """auto-detect the MCP server dist/index.js."""
    candidates = [
        pathlib.Path.home() / "Development" / "roblox-opencloud-mcp-server" / "dist" / "index.js",
        pathlib.Path("../roblox-opencloud-mcp-server/dist/index.js").resolve(),
        pathlib.Path("./roblox-opencloud-mcp-server/dist/index.js").resolve(),
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    sys.exit(
        "error: cannot find MCP server dist/index.js.\n"
        "run: npm run build in ~/Development/roblox-opencloud-mcp-server/\n"
        "or pass --server-path explicitly."
    )


def _get_workflow_registry() -> dict:
    """lazy import to avoid circular deps and keep startup fast."""
    from creator_ops.workflows.health_audit import HealthAuditWorkflow
    from creator_ops.workflows.monetization_setup import MonetizationSetupWorkflow
    from creator_ops.workflows.datastore_maintenance import DataStoreMaintenanceWorkflow
    from creator_ops.workflows.price_experiment import PriceExperimentWorkflow

    return {
        "health-audit": HealthAuditWorkflow,
        "monetization-setup": MonetizationSetupWorkflow,
        "datastore-maintenance": DataStoreMaintenanceWorkflow,
        "price-experiment": PriceExperimentWorkflow,
    }


async def main() -> None:
    parser = argparse.ArgumentParser(description="creator-ops agent — autonomous roblox creator operations")
    parser.add_argument("--workflow", required=True, help="workflow to run")
    parser.add_argument("--universe", required=True, help="universe ID")
    parser.add_argument("--place", required=True, help="place ID")
    parser.add_argument("--dry-run", action="store_true", help="plan without executing writes")
    parser.add_argument("--output-dir", default="./output", help="report output directory")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--server-path", default=None, help="path to MCP server dist/index.js")
    args = parser.parse_args()

    registry = _get_workflow_registry()
    if args.workflow not in registry:
        sys.exit(f"error: unknown workflow '{args.workflow}'. available: {', '.join(registry.keys())}")

    server_path = args.server_path or _find_server_path()
    api_key = os.environ.get("ROBLOX_API_KEY")
    if not api_key:
        sys.exit("error: ROBLOX_API_KEY environment variable required")

    rate_limiter = TokenBucket()
    logger = StructuredLogger(args.workflow, verbose=args.verbose)
    reporter = ReportGenerator(pathlib.Path(args.output_dir), args.workflow)
    client = MCPClient(server_path, api_key, rate_limiter, logger)

    try:
        await client.connect()
        workflow_cls = registry[args.workflow]
        workflow = workflow_cls(
            client=client,
            universe_id=args.universe,
            place_id=args.place,
            logger=logger,
            reporter=reporter,
            dry_run=args.dry_run,
        )
        await workflow.run()
    except KeyboardInterrupt:
        logger.log_event("interrupted")
    except Exception as exc:
        logger.log_error(f"workflow failed: {exc}", exc)
        sys.exit(1)
    finally:
        await client.disconnect()

    stats = logger.get_summary()
    print(f"\ndone. {stats['total_calls']} tool calls in {stats['elapsed_seconds']:.1f}s.", file=sys.stderr)


if __name__ == "__main__":
    asyncio.run(main())
