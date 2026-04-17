"""data store maintenance workflow.

scans all three state surfaces (standard data stores, ordered data stores,
memory stores), identifies anomalies, and offers cleanup operations.
"""

from __future__ import annotations

import json
from typing import Any

from ..base_workflow import BaseWorkflow
from ..errors import MCPToolError
from ..types import Action, APIGap, Finding, WorkflowResult


SIZE_WARN_KB = 500
SIZE_CRITICAL_KB = 4000
MAX_STORES = 50
MAX_ENTRIES_PER_STORE = 200
SAMPLE_SIZE = 20


class DataStoreMaintenanceWorkflow(BaseWorkflow):

    @property
    def name(self) -> str:
        return "Data Store Maintenance"

    def required_tools(self) -> list[str]:
        return [
            "roblox_list_data_stores",
            "roblox_list_data_store_entries",
            "roblox_get_data_store_entry",
        ]

    async def validate(self) -> list[str]:
        errors = []
        try:
            await self.call("roblox_get_universe", universe_id=self.universe_id)
        except MCPToolError:
            errors.append(f"cannot access universe {self.universe_id}")
        return errors

    async def execute(self) -> WorkflowResult:
        findings: list[Finding] = []
        actions: list[Action] = []
        gaps: list[APIGap] = []
        store_summaries: list[dict] = []

        # phase 1: standard data stores
        self.logger.log_event("phase 1: scanning standard data stores")
        std_findings, std_actions, std_summaries = await self._scan_standard_stores()
        findings.extend(std_findings)
        actions.extend(std_actions)
        store_summaries.extend(std_summaries)

        # phase 2: ordered data stores
        self.logger.log_event("phase 2: scanning ordered data stores")
        ods_findings, ods_summaries = await self._scan_ordered_stores()
        findings.extend(ods_findings)
        store_summaries.extend(ods_summaries)

        # phase 3: memory stores
        self.logger.log_event("phase 3: scanning memory stores")
        ms_findings, ms_summaries = await self._scan_memory_stores()
        findings.extend(ms_findings)
        store_summaries.extend(ms_summaries)

        # record gaps
        gaps.append(APIGap(
            gap_name="no_list_queues_api",
            description="cannot list memory store queues — must know queue names in advance",
            workaround_used="check known queue names from seed data",
            impact="maintenance scan cannot discover unknown queues",
            ideal_api="GET /cloud/v2/universes/{id}/memory-store/queues",
            tools_used_as_workaround=1,
        ))
        gaps.append(APIGap(
            gap_name="no_list_sorted_maps_api",
            description="cannot list memory store sorted maps — must know map names in advance",
            workaround_used="check known map names from seed data",
            impact="maintenance scan cannot discover unknown sorted maps",
            ideal_api="GET /cloud/v2/universes/{id}/memory-store/sorted-maps",
            tools_used_as_workaround=1,
        ))
        gaps.append(APIGap(
            gap_name="no_list_ordered_stores_api",
            description="cannot list all ordered data stores — must know store names in advance",
            workaround_used="check known store name patterns (Leaderboard_*)",
            impact="maintenance scan may miss ordered stores with non-standard names",
            ideal_api="GET /cloud/v2/universes/{id}/ordered-data-stores",
            tools_used_as_workaround=1,
        ))

        critical = sum(1 for f in findings if f.severity == "critical")
        warnings = sum(1 for f in findings if f.severity == "warning")
        info = sum(1 for f in findings if f.severity == "info")
        cleanup_count = len(actions)

        summary = (
            f"Scanned {len(store_summaries)} stores across 3 state surfaces. "
            f"{len(findings)} findings ({critical} critical, {warnings} warnings, {info} info). "
            f"{cleanup_count} cleanup actions {'taken' if not self.dry_run else 'proposed'}. "
            f"3 API gaps limit discovery of memory stores and ordered stores."
        )

        return WorkflowResult(
            workflow_name=self.name,
            status="success",
            summary=summary,
            findings=findings,
            actions_taken=actions,
            gaps_encountered=gaps,
            recommendations=self._build_recommendations(findings),
            metadata={"store_summaries": store_summaries},
        )

    async def _scan_standard_stores(self) -> tuple[list[Finding], list[Action], list[dict]]:
        findings: list[Finding] = []
        actions: list[Action] = []
        summaries: list[dict] = []

        try:
            stores = await self.paginate_all(
                "roblox_list_data_stores",
                {"universe_id": self.universe_id},
                "dataStores",
                max_pages=5,
            )
        except MCPToolError as e:
            findings.append(Finding("warning", "scan_error", f"could not list data stores: {e}"))
            return findings, actions, summaries

        findings.append(Finding("info", "store_count", f"{len(stores)} standard data stores found"))

        for store in stores[:MAX_STORES]:
            store_name = store.get("name", "?")
            store_summary: dict[str, Any] = {"name": store_name, "type": "standard", "entries": 0, "anomalies": []}

            try:
                entries = await self.paginate_all(
                    "roblox_list_data_store_entries",
                    {"universe_id": self.universe_id, "data_store_name": store_name},
                    "entries",
                    max_pages=min(MAX_ENTRIES_PER_STORE // 20, 10),
                )
            except MCPToolError:
                findings.append(Finding("warning", "scan_error", f"could not list entries in '{store_name}'"))
                continue

            store_summary["entries"] = len(entries)
            if not entries:
                findings.append(Finding("info", "empty_store", f"'{store_name}' has no entries", f"DataStore:{store_name}"))
                summaries.append(store_summary)
                continue

            # collect key names for analysis — strip "global/" scope prefix from v2 API
            key_names = []
            for e in entries:
                k = e.get("key", e.get("id", ""))
                if "/" in k:
                    k = k.split("/", 1)[-1]
                key_names.append(k)

            # key naming analysis
            naming_findings = self._analyze_key_naming(key_names, f"DataStore:{store_name}")
            findings.extend(naming_findings)
            store_summary["anomalies"].extend([f.category for f in naming_findings])

            # near-duplicate detection
            dup_findings = self._detect_near_duplicates(key_names, f"DataStore:{store_name}")
            findings.extend(dup_findings)

            # sample entries for detailed inspection
            sample_keys = key_names[:SAMPLE_SIZE]
            for key in sample_keys:
                if not key:
                    continue
                try:
                    entry_data = await self.call(
                        "roblox_get_data_store_entry",
                        universe_id=self.universe_id,
                        data_store_name=store_name,
                        entry_id=key,
                    )

                    # size check
                    raw = json.dumps(entry_data, default=str)
                    size_kb = len(raw) / 1024
                    if size_kb > SIZE_CRITICAL_KB:
                        findings.append(Finding("critical", "oversized_entry", f"{size_kb:.0f}KB (>4MB limit)", f"DataStore:{store_name}/{key}"))
                        store_summary["anomalies"].append("oversized")
                    elif size_kb > SIZE_WARN_KB:
                        findings.append(Finding("warning", "large_entry", f"{size_kb:.0f}KB (>500KB)", f"DataStore:{store_name}/{key}"))
                        store_summary["anomalies"].append("large")

                    # null/empty check
                    if entry_data is None or entry_data == "" or entry_data == {} or entry_data == []:
                        findings.append(Finding("warning", "empty_value", "null/empty value", f"DataStore:{store_name}/{key}"))
                        store_summary["anomalies"].append("empty")

                        # cleanup: delete empty entries in non-dry-run
                        if not self.dry_run:
                            try:
                                await self.call(
                                    "roblox_delete_data_store_entry",
                                    universe_id=self.universe_id,
                                    data_store_name=store_name,
                                    entry_id=key,
                                )
                                actions.append(Action(
                                    tool_name="roblox_delete_data_store_entry",
                                    description=f"deleted empty entry '{key}'",
                                    arguments={"store": store_name, "key": key},
                                    result_summary="deleted",
                                ))
                            except MCPToolError:
                                pass
                        else:
                            actions.append(Action(
                                tool_name="roblox_delete_data_store_entry",
                                description=f"would delete empty entry '{key}'",
                                arguments={"store": store_name, "key": key},
                                result_summary="proposed",
                                was_dry_run=True,
                            ))

                    # check if entry looks like a counter (single numeric value)
                    if isinstance(entry_data, (int, float)):
                        findings.append(Finding("info", "counter_pattern", f"single numeric value ({entry_data}) — consider using atomic increment", f"DataStore:{store_name}/{key}"))

                except MCPToolError:
                    pass

            # revision audit (sample 3 entries)
            if self.client.has_tool("roblox_list_data_store_entry_revisions"):
                for key in sample_keys[:3]:
                    if not key:
                        continue
                    try:
                        revisions = await self.call(
                            "roblox_list_data_store_entry_revisions",
                            universe_id=self.universe_id,
                            data_store_name=store_name,
                            entry_id=key,
                        )
                        rev_list = revisions.get("versions", revisions.get("revisions", []))
                        if len(rev_list) > 50:
                            findings.append(Finding("info", "hot_key", f"{len(rev_list)} revisions (high-contention key)", f"DataStore:{store_name}/{key}"))
                    except MCPToolError:
                        pass

            summaries.append(store_summary)

        return findings, actions, summaries

    async def _scan_ordered_stores(self) -> tuple[list[Finding], list[dict]]:
        findings: list[Finding] = []
        summaries: list[dict] = []

        if not self.client.has_tool("roblox_list_ordered_data_store_entries"):
            return findings, summaries

        known_stores = ["Leaderboard_Coins", "Leaderboard_Level", "Leaderboard_AllTime", "Leaderboard_Weekly"]
        for store_name in known_stores:
            try:
                result = await self.call(
                    "roblox_list_ordered_data_store_entries",
                    universe_id=self.universe_id,
                    ordered_data_store_name=store_name,
                    page_size=100,
                )
                entries = result.get("entries", [])
                if not entries:
                    continue

                summary = {"name": store_name, "type": "ordered", "entries": len(entries), "anomalies": []}

                for entry in entries:
                    val = entry.get("value", 0)
                    eid = entry.get("id", "?")
                    if val == 0:
                        findings.append(Finding("info", "zero_value", f"zero value in ordered store", f"OrderedStore:{store_name}/{eid}"))
                        summary["anomalies"].append("zero_value")
                    if val < 0:
                        findings.append(Finding("warning", "negative_value", f"negative value ({val})", f"OrderedStore:{store_name}/{eid}"))
                        summary["anomalies"].append("negative_value")

                summaries.append(summary)

            except MCPToolError:
                pass  # store doesn't exist

        if summaries:
            findings.append(Finding("info", "ordered_store_count", f"{len(summaries)} ordered data stores found"))

        return findings, summaries

    async def _scan_memory_stores(self) -> tuple[list[Finding], list[dict]]:
        findings: list[Finding] = []
        summaries: list[dict] = []

        # sorted maps
        if self.client.has_tool("roblox_list_memory_store_sorted_map_items"):
            known_maps = ["SessionTracker", "PriceExp_Revenue"]
            for map_name in known_maps:
                try:
                    result = await self.call(
                        "roblox_list_memory_store_sorted_map_items",
                        universe_id=self.universe_id,
                        sorted_map_name=map_name,
                        page_size=50,
                    )
                    items = result.get("items", [])
                    if items:
                        summary = {"name": map_name, "type": "memory_sorted_map", "entries": len(items), "anomalies": []}
                        findings.append(Finding("info", "memory_map", f"sorted map '{map_name}' has {len(items)} items"))
                        summaries.append(summary)
                except MCPToolError:
                    pass  # ephemeral, expected

        # queues — can only check if readable
        if self.client.has_tool("roblox_memory_store_queue_read"):
            known_queues = ["EventStream", "PriceExp_Events"]
            for queue_name in known_queues:
                try:
                    result = await self.call(
                        "roblox_memory_store_queue_read",
                        universe_id=self.universe_id,
                        queue_name=queue_name,
                        count=1,
                        invisibility_window="5s",
                    )
                    items = result.get("items", result.get("entries", []))
                    if items:
                        findings.append(Finding("info", "memory_queue", f"queue '{queue_name}' has items"))
                        summaries.append({"name": queue_name, "type": "memory_queue", "entries": "1+", "anomalies": []})
                        # discard the peeked item to put it back
                        if self.client.has_tool("roblox_memory_store_queue_discard"):
                            try:
                                item_ids = [i.get("id", i.get("itemId", "")) for i in items if i.get("id") or i.get("itemId")]
                                # actually don't discard — we just peeked with invisibility window
                                # items will reappear after 5s
                            except Exception:
                                pass
                except MCPToolError:
                    pass  # ephemeral

        return findings, summaries

    def _analyze_key_naming(self, keys: list[str], resource: str) -> list[Finding]:
        findings = []
        if not keys:
            return findings

        # detect dominant pattern
        snake_case = sum(1 for k in keys if "_" in k and k == k.lower())
        camel_case = sum(1 for k in keys if not "_" in k and k != k.lower() and k != k.upper())
        upper = sum(1 for k in keys if k == k.upper() and len(k) > 1)
        total = len(keys)

        patterns = []
        if snake_case > total * 0.3:
            patterns.append(f"snake_case ({snake_case})")
        if camel_case > total * 0.3:
            patterns.append(f"camelCase ({camel_case})")
        if upper > total * 0.3:
            patterns.append(f"UPPER ({upper})")

        if len(patterns) > 1:
            findings.append(Finding("info", "naming_inconsistency", f"mixed key naming: {', '.join(patterns)}", resource))

        # find outliers
        if snake_case >= total * 0.6:
            outliers = [k for k in keys if k != k.lower()]
            for k in outliers[:3]:
                findings.append(Finding("info", "naming_outlier", f"key '{k}' doesn't match dominant snake_case pattern", resource))

        return findings

    def _detect_near_duplicates(self, keys: list[str], resource: str) -> list[Finding]:
        findings = []
        lower_map: dict[str, list[str]] = {}
        for k in keys:
            lk = k.lower()
            lower_map.setdefault(lk, []).append(k)

        for lk, variants in lower_map.items():
            if len(variants) > 1:
                findings.append(Finding("warning", "near_duplicate", f"near-duplicate keys (differ only by case): {variants}", resource))
        return findings

    def _build_recommendations(self, findings: list[Finding]) -> list[str]:
        recs = []
        categories = {f.category for f in findings}

        if "oversized_entry" in categories:
            recs.append("split oversized entries (>4MB) into multiple keys or compress data")
        if "large_entry" in categories:
            recs.append("review large entries (>500KB) — consider whether all fields are needed per-read")
        if "empty_value" in categories:
            recs.append("clean up empty/null entries to reduce quota usage")
        if "near_duplicate" in categories:
            recs.append("normalize key casing to prevent near-duplicate entries")
        if "counter_pattern" in categories:
            recs.append("migrate single-number entries to use roblox_increment_data_store_entry for race-safe atomic updates")
        if "hot_key" in categories:
            recs.append("investigate high-revision keys for potential write contention issues")
        if "naming_inconsistency" in categories:
            recs.append("adopt a consistent key naming convention (snake_case recommended)")

        recs.append("note: memory store queues and sorted maps cannot be listed by name (no discovery API) — maintenance relies on known names")
        return recs
