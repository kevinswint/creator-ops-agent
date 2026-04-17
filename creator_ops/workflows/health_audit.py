"""experience health audit workflow.

comprehensive read-only inspection across every available domain
of the MCP server's 96-tool surface.
"""

from __future__ import annotations

import json
from typing import Any

from ..base_workflow import BaseWorkflow
from ..errors import MCPToolError
from ..types import APIGap, Finding, WorkflowResult


class HealthAuditWorkflow(BaseWorkflow):

    @property
    def name(self) -> str:
        return "Experience Health Audit"

    def required_tools(self) -> list[str]:
        return [
            "roblox_get_universe",
            "roblox_get_place",
            "roblox_list_developer_products",
            "roblox_list_game_passes",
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
        gaps: list[APIGap] = []
        actions = []

        # 1. universe metadata
        self.logger.log_event("checking universe metadata")
        universe = await self.call("roblox_get_universe", universe_id=self.universe_id)
        findings.extend(self._check_universe(universe))

        # 2. place metadata
        self.logger.log_event("checking place metadata")
        try:
            place = await self.call("roblox_get_place", universe_id=self.universe_id, place_id=self.place_id)
            findings.extend(self._check_place(place))
        except MCPToolError as e:
            findings.append(Finding("warning", "place_access", f"could not read place: {e}"))

        # 3. developer products
        self.logger.log_event("checking developer products")
        products = []
        try:
            products = await self.paginate_all(
                "roblox_list_developer_products",
                {"universe_id": self.universe_id},
                "products",
            )
            findings.extend(self._check_products(products))
        except MCPToolError as e:
            findings.append(Finding("warning", "scope_missing", f"could not list developer products: {e}", "DevProducts"))

        # 4. game passes
        self.logger.log_event("checking game passes")
        passes = []
        try:
            passes = await self.paginate_all(
                "roblox_list_game_passes",
                {"universe_id": self.universe_id},
                "gamePasses",
            )
            findings.extend(self._check_game_passes(passes))
        except MCPToolError as e:
            findings.append(Finding("warning", "scope_missing", f"could not list game passes: {e}", "GamePasses"))

        # 5. standard data stores
        self.logger.log_event("checking standard data stores")
        ds_findings = await self._check_data_stores()
        findings.extend(ds_findings)

        # 6. ordered data stores
        self.logger.log_event("checking ordered data stores")
        ods_findings = await self._check_ordered_data_stores()
        findings.extend(ods_findings)

        # 7. memory stores
        self.logger.log_event("checking memory stores")
        ms_findings = await self._check_memory_stores()
        findings.extend(ms_findings)

        # 8. configs
        self.logger.log_event("checking configs")
        config_findings = await self._check_configs()
        findings.extend(config_findings)

        # 9. badges
        self.logger.log_event("checking badges")
        badge_findings = await self._check_badges()
        findings.extend(badge_findings)

        # 10. secrets
        self.logger.log_event("checking secrets")
        secret_findings = await self._check_secrets()
        findings.extend(secret_findings)

        # 11. user restrictions
        self.logger.log_event("checking user restrictions")
        restriction_findings = await self._check_user_restrictions()
        findings.extend(restriction_findings)

        # record gaps for domains we can't check
        gaps.append(APIGap(
            gap_name="no_analytics_api",
            description="cannot read DAU, revenue, retention, or engagement metrics",
            impact="health audit cannot assess business performance",
            ideal_api="GET /cloud/v2/universes/{id}/analytics?metrics=dau,revenue&period=7d",
        ))
        gaps.append(APIGap(
            gap_name="no_error_logs_api",
            description="cannot read script errors, crash reports, or server diagnostics",
            impact="health audit cannot assess runtime stability",
            ideal_api="GET /cloud/v2/universes/{id}/error-logs?severity=error&limit=100",
        ))
        gaps.append(APIGap(
            gap_name="no_experiments_api",
            description="cannot check running A/B tests or experiment results",
            impact="health audit cannot assess experimentation hygiene",
            ideal_api="GET /cloud/v2/universes/{id}/experiments?status=running",
        ))
        gaps.append(APIGap(
            gap_name="no_server_performance_api",
            description="cannot read server CPU, memory, or network metrics",
            impact="health audit cannot assess infrastructure health",
            ideal_api="GET /cloud/v2/universes/{id}/servers/performance",
        ))

        # compute health score
        score = 100
        for f in findings:
            if f.severity == "critical":
                score -= 20
            elif f.severity == "warning":
                score -= 5
        score = max(0, score)

        critical_count = sum(1 for f in findings if f.severity == "critical")
        warning_count = sum(1 for f in findings if f.severity == "warning")
        info_count = sum(1 for f in findings if f.severity == "info")

        summary = (
            f"Health score: {score}/100. "
            f"{len(findings)} findings ({critical_count} critical, {warning_count} warnings, {info_count} info). "
            f"Checked {len(products)} dev products, {len(passes)} game passes. "
            f"4 domains could not be checked due to missing APIs."
        )

        return WorkflowResult(
            workflow_name=self.name,
            status="success",
            summary=summary,
            findings=findings,
            actions_taken=actions,
            gaps_encountered=gaps,
            recommendations=self._build_recommendations(findings, score),
            metadata={"health_score": score, "products": len(products), "passes": len(passes)},
        )

    def _check_universe(self, data: dict) -> list[Finding]:
        findings = []
        desc = data.get("description", "")
        if not desc or len(desc) < 10:
            findings.append(Finding("warning", "missing_description", "universe has no meaningful description", "Universe"))
        visibility = data.get("visibility", "")
        if visibility == "PRIVATE":
            findings.append(Finding("info", "visibility", "universe is set to PRIVATE", "Universe"))
        # check platform flags
        for platform in ["desktopEnabled", "mobileEnabled", "tabletEnabled"]:
            if not data.get(platform, True):
                findings.append(Finding("info", "platform_disabled", f"{platform} is disabled", "Universe"))
        return findings

    def _check_place(self, data: dict) -> list[Finding]:
        findings = []
        desc = data.get("description", "")
        if not desc or len(desc) < 10:
            findings.append(Finding("warning", "missing_description", "place has no meaningful description", "Place"))
        server_size = data.get("serverSize", 0)
        if server_size and server_size < 10:
            findings.append(Finding("info", "server_size", f"server size is very small ({server_size})", "Place"))
        if server_size and server_size > 500:
            findings.append(Finding("info", "server_size", f"server size is very large ({server_size})", "Place"))
        return findings

    def _check_products(self, products: list[dict]) -> list[Finding]:
        findings = []
        if not products:
            findings.append(Finding("info", "no_products", "no developer products found"))
            return findings

        names = [p.get("name", p.get("displayName", "")) for p in products]
        for p in products:
            name = p.get("name", p.get("displayName", "?"))
            desc = p.get("description", "")
            price = p.get("priceInRobux") or p.get("priceInformation", {}).get("priceInRobux") if isinstance(p.get("priceInformation"), dict) else p.get("priceInRobux")
            if not desc:
                findings.append(Finding("warning", "missing_description", f"dev product '{name}' has no description", f"DevProduct:{name}"))
            if price == 0:
                findings.append(Finding("info", "free_product", f"dev product '{name}' is free (R$0)", f"DevProduct:{name}"))
            if price is not None and price > 10000:
                findings.append(Finding("warning", "high_price", f"dev product '{name}' is R${price} (very high)", f"DevProduct:{name}"))

        # check naming consistency
        patterns = set()
        for n in names:
            if "_" in n:
                patterns.add("snake_case")
            elif " " in n:
                patterns.add("spaces")
            else:
                patterns.add("no_separator")
        if len(patterns) > 1:
            findings.append(Finding("info", "naming_inconsistency", f"mixed naming conventions in dev products: {patterns}"))

        return findings

    def _check_game_passes(self, passes: list[dict]) -> list[Finding]:
        findings = []
        if not passes:
            findings.append(Finding("info", "no_passes", "no game passes found"))
            return findings

        for gp in passes:
            name = gp.get("name", gp.get("displayName", "?"))
            desc = gp.get("description", "")
            for_sale = gp.get("isForSale", gp.get("forSale", False))
            if not desc:
                findings.append(Finding("warning", "missing_description", f"game pass '{name}' has no description", f"GamePass:{name}"))
            if not for_sale:
                findings.append(Finding("warning", "not_for_sale", f"game pass '{name}' is not for sale (forgotten?)", f"GamePass:{name}"))
        return findings

    async def _check_data_stores(self) -> list[Finding]:
        findings = []
        try:
            stores = await self.paginate_all(
                "roblox_list_data_stores",
                {"universe_id": self.universe_id},
                "dataStores",
            )
        except MCPToolError:
            findings.append(Finding("warning", "data_stores", "could not list data stores"))
            return findings

        if not stores:
            findings.append(Finding("info", "no_data_stores", "no standard data stores found"))
            return findings

        findings.append(Finding("info", "data_store_count", f"{len(stores)} data stores found"))

        for store in stores[:10]:  # sample up to 10 stores
            store_name = store.get("name", "?")
            try:
                entries = await self.paginate_all(
                    "roblox_list_data_store_entries",
                    {"universe_id": self.universe_id, "data_store_name": store_name},
                    "entries",
                    max_pages=5,
                )
            except MCPToolError:
                findings.append(Finding("warning", "data_store_access", f"could not list entries in '{store_name}'", f"DataStore:{store_name}"))
                continue

            if not entries:
                findings.append(Finding("info", "empty_store", f"data store '{store_name}' has no entries (orphaned?)", f"DataStore:{store_name}"))
                continue

            # sample entries for size/structure checks — v2 API returns id as "global/keyname"
            sample_keys = []
            for e in entries[:10]:
                k = e.get("key", e.get("id", ""))
                if "/" in k:
                    k = k.split("/", 1)[-1]  # strip scope prefix
                sample_keys.append(k)
            for key in sample_keys:
                if not key:
                    continue
                try:
                    entry = await self.call("roblox_get_data_store_entry", universe_id=self.universe_id, data_store_name=store_name, entry_id=key)
                    raw = json.dumps(entry, default=str)
                    size_kb = len(raw) / 1024
                    if size_kb > 4000:
                        findings.append(Finding("critical", "oversized_entry", f"entry is {size_kb:.0f}KB (>4MB limit)", f"DataStore:{store_name}/{key}"))
                    elif size_kb > 500:
                        findings.append(Finding("warning", "large_entry", f"entry is {size_kb:.0f}KB (>500KB)", f"DataStore:{store_name}/{key}"))
                    # check for null/empty
                    if entry is None or entry == "" or entry == {}:
                        findings.append(Finding("warning", "empty_value", "entry has null/empty value", f"DataStore:{store_name}/{key}"))
                except MCPToolError:
                    pass

            # check key naming patterns — strip scope prefix
            key_names = []
            for e in entries:
                k = e.get("key", e.get("id", ""))
                if "/" in k:
                    k = k.split("/", 1)[-1]
                key_names.append(k)
            if key_names:
                has_upper = any(k != k.lower() for k in key_names)
                has_lower = any(k != k.upper() for k in key_names)
                if has_upper and has_lower:
                    upper_keys = [k for k in key_names if k != k.lower() and k != k.upper()]
                    if upper_keys and len(upper_keys) < len(key_names) * 0.3:
                        findings.append(Finding("info", "naming_inconsistency", f"mixed case in keys ({len(upper_keys)} mixed case out of {len(key_names)})", f"DataStore:{store_name}"))

        return findings

    async def _check_ordered_data_stores(self) -> list[Finding]:
        findings = []
        if not self.client.has_tool("roblox_list_ordered_data_store_entries"):
            return findings

        known_stores = ["Leaderboard_Coins", "Leaderboard_Level", "Leaderboard_AllTime", "Leaderboard_Weekly"]
        for store_name in known_stores:
            try:
                entries = await self.call(
                    "roblox_list_ordered_data_store_entries",
                    universe_id=self.universe_id,
                    ordered_data_store_name=store_name,
                    page_size=10,
                )
                items = entries.get("entries", [])
                if items:
                    findings.append(Finding("info", "ordered_store", f"ordered store '{store_name}' has {len(items)}+ entries"))
                    # check for zero/negative values
                    for item in items:
                        val = item.get("value", 0)
                        if val == 0:
                            findings.append(Finding("info", "zero_value", f"entry with zero value", f"OrderedStore:{store_name}/{item.get('id', '?')}"))
                        elif val < 0:
                            findings.append(Finding("warning", "negative_value", f"entry with negative value ({val})", f"OrderedStore:{store_name}/{item.get('id', '?')}"))
            except MCPToolError:
                pass  # store doesn't exist, that's fine

        return findings

    async def _check_memory_stores(self) -> list[Finding]:
        findings = []
        if not self.client.has_tool("roblox_list_memory_store_sorted_map_items"):
            return findings

        known_maps = ["SessionTracker"]
        for map_name in known_maps:
            try:
                items = await self.call(
                    "roblox_list_memory_store_sorted_map_items",
                    universe_id=self.universe_id,
                    sorted_map_name=map_name,
                    page_size=10,
                )
                entries = items.get("items", [])
                if entries:
                    findings.append(Finding("info", "memory_store", f"sorted map '{map_name}' has {len(entries)} items (ephemeral)"))
            except MCPToolError:
                pass  # ephemeral, expected to be missing

        return findings

    async def _check_configs(self) -> list[Finding]:
        findings = []
        if not self.client.has_tool("roblox_get_config"):
            return findings

        try:
            config = await self.call("roblox_get_config", universe_id=self.universe_id, repository="InExperienceConfig")
            if not config or config == {}:
                findings.append(Finding("warning", "empty_config", "published config is empty"))
        except MCPToolError:
            findings.append(Finding("info", "no_config", "no published config found"))

        # check for unpublished draft
        try:
            draft = await self.call("roblox_get_config_draft", universe_id=self.universe_id, repository="InExperienceConfig")
            if draft and draft != {}:
                findings.append(Finding("info", "unpublished_draft", "config has unpublished draft changes"))
        except MCPToolError:
            pass

        # check revision history
        if self.client.has_tool("roblox_list_config_revisions"):
            try:
                revisions = await self.call("roblox_list_config_revisions", universe_id=self.universe_id, repository="InExperienceConfig")
                rev_list = revisions.get("revisions", [])
                if len(rev_list) <= 1:
                    findings.append(Finding("info", "config_history", "config has never been updated (only 1 revision)"))
            except MCPToolError:
                pass

        return findings

    async def _check_badges(self) -> list[Finding]:
        findings = []
        if not self.client.has_tool("roblox_list_universe_badges"):
            return findings

        try:
            badges = await self.call("roblox_list_universe_badges", universe_id=self.universe_id)
            badge_list = badges.get("data", badges.get("badges", []))
            if not badge_list:
                findings.append(Finding("info", "no_badges", "no badges found for this experience"))
            else:
                findings.append(Finding("info", "badge_count", f"{len(badge_list)} badges found"))
                for b in badge_list:
                    if not b.get("enabled", True):
                        findings.append(Finding("info", "disabled_badge", f"badge '{b.get('name', '?')}' is disabled", f"Badge:{b.get('name', '?')}"))
                    if not b.get("description", ""):
                        findings.append(Finding("warning", "missing_description", f"badge '{b.get('name', '?')}' has no description", f"Badge:{b.get('name', '?')}"))
        except MCPToolError:
            pass

        # check quota
        if self.client.has_tool("roblox_get_universe_badge_quota"):
            try:
                quota = await self.call("roblox_get_universe_badge_quota", universe_id=self.universe_id)
                findings.append(Finding("info", "badge_quota", f"badge quota: {json.dumps(quota)}"))
            except MCPToolError:
                pass

        return findings

    async def _check_secrets(self) -> list[Finding]:
        findings = []
        if not self.client.has_tool("roblox_list_secrets"):
            return findings

        try:
            secrets = await self.call("roblox_list_secrets", universe_id=self.universe_id)
            secret_list = secrets.get("secrets", secrets.get("universeSecrets", []))
            if not secret_list:
                findings.append(Finding("info", "no_secrets", "no universe secrets configured (webhooks, API keys, etc. may be needed)"))
            else:
                findings.append(Finding("info", "secrets_count", f"{len(secret_list)} secrets configured"))
        except MCPToolError:
            pass

        return findings

    async def _check_user_restrictions(self) -> list[Finding]:
        findings = []
        if not self.client.has_tool("roblox_list_user_restrictions"):
            return findings

        try:
            restrictions = await self.call("roblox_list_user_restrictions", universe_id=self.universe_id)
            bans = restrictions.get("userRestrictions", [])
            if bans:
                permanent = sum(1 for b in bans if not b.get("duration"))
                findings.append(Finding("info", "active_bans", f"{len(bans)} active user restrictions ({permanent} permanent)"))
                if permanent > 50:
                    findings.append(Finding("warning", "many_permanent_bans", f"{permanent} permanent bans — may indicate a moderation issue"))
        except MCPToolError:
            pass

        return findings

    def _build_recommendations(self, findings: list[Finding], score: int) -> list[str]:
        recs = []
        categories = {f.category for f in findings}

        if "missing_description" in categories:
            recs.append("add descriptions to all products, passes, and badges — they're visible to players and affect discoverability")
        if "not_for_sale" in categories:
            recs.append("review game passes marked 'not for sale' — some may be forgotten drafts")
        if "oversized_entry" in categories or "large_entry" in categories:
            recs.append("audit oversized data store entries — entries near the 4MB limit risk write failures")
        if "empty_value" in categories:
            recs.append("clean up empty/null data store entries to reduce quota consumption")
        if "empty_config" in categories or "no_config" in categories:
            recs.append("set up a published config for dynamic game settings (difficulty, events, feature flags)")
        if "no_badges" in categories:
            recs.append("create engagement badges (first win, level milestones, spending tiers) to drive retention")
        if "no_secrets" in categories:
            recs.append("configure universe secrets for any external service integrations (webhooks, analytics)")
        if score < 50:
            recs.append("health score is below 50 — prioritize fixing critical findings before shipping updates")

        recs.append("note: this audit cannot check analytics, error logs, experiments, or server performance (no Open Cloud APIs exist for these)")
        return recs
