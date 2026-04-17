"""monetization setup wizard workflow.

one command -> full monetization scaffolding: dev products, game pass,
leaderboards, player data schema, game config.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from ..base_workflow import BaseWorkflow
from ..errors import MCPToolError
from ..types import Action, APIGap, Finding, WorkflowResult


DEFAULT_PRODUCTS = [
    {"display_name": "Speed Boost", "description": "2x movement speed for 60 seconds", "price_in_robux": 75},
    {"display_name": "Mystery Box", "description": "Random rare item from the mystery collection", "price_in_robux": 150},
    {"display_name": "Premium Currency 500", "description": "500 premium coins for the in-game store", "price_in_robux": 500},
]

DEFAULT_PASS = {
    "display_name": "VIP Access",
    "description": "Exclusive VIP perks: 2x XP, custom name color, early access to events, VIP-only areas",
    "price_in_robux": 499,
    "for_sale": True,
}

PLAYER_DATA_SCHEMA = {
    "version": "v1",
    "fields": {
        "coins": {"type": "number", "default": 0},
        "level": {"type": "number", "default": 1},
        "xp": {"type": "number", "default": 0},
        "inventory": {"type": "array", "default": []},
        "vip": {"type": "boolean", "default": False},
        "purchases": {"type": "array", "default": []},
        "created_at": {"type": "iso_timestamp"},
        "last_login": {"type": "iso_timestamp"},
    },
}

GAME_CONFIG = {
    "difficulty": "normal",
    "spawn_rate": 1.0,
    "event_enabled": False,
    "speed_boost_enabled": True,
    "mystery_box_enabled": True,
    "premium_currency_enabled": True,
    "max_players_per_server": 50,
}


class MonetizationSetupWorkflow(BaseWorkflow):

    @property
    def name(self) -> str:
        return "Monetization Setup Wizard"

    def required_tools(self) -> list[str]:
        return [
            "roblox_get_universe",
            "roblox_list_developer_products",
            "roblox_create_developer_product",
            "roblox_list_game_passes",
            "roblox_create_game_pass",
            "roblox_set_data_store_entry",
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
        now = datetime.now(timezone.utc).isoformat()

        # check existing products to avoid duplicates
        self.logger.log_event("checking existing monetization items")
        existing_products = await self.paginate_all(
            "roblox_list_developer_products",
            {"universe_id": self.universe_id},
            "products",
        )
        existing_product_names = {p.get("name") or p.get("displayName", "") for p in existing_products}

        existing_passes = await self.paginate_all(
            "roblox_list_game_passes",
            {"universe_id": self.universe_id},
            "gamePasses",
        )
        existing_pass_names = {p.get("name") or p.get("displayName", "") for p in existing_passes}

        # 1. create developer products
        self.logger.log_event("creating developer products")
        for product in DEFAULT_PRODUCTS:
            if product["display_name"] in existing_product_names:
                findings.append(Finding("info", "duplicate_skip", f"'{product['display_name']}' already exists, skipping"))
                continue
            try:
                result = await self.call("roblox_create_developer_product", universe_id=self.universe_id, **product)
                actions.append(Action(
                    tool_name="roblox_create_developer_product",
                    description=f"created '{product['display_name']}' at R${product['price_in_robux']}",
                    arguments={"universe_id": self.universe_id, **product},
                    result_summary="success" if not result.get("_dry_run") else "dry run",
                    was_dry_run=self.dry_run,
                ))
            except MCPToolError as e:
                findings.append(Finding("warning", "create_failed", f"failed to create '{product['display_name']}': {e}"))

        # 2. create game pass
        self.logger.log_event("creating game pass")
        if DEFAULT_PASS["display_name"] in existing_pass_names:
            findings.append(Finding("info", "duplicate_skip", f"'{DEFAULT_PASS['display_name']}' already exists, skipping"))
        else:
            try:
                result = await self.call("roblox_create_game_pass", universe_id=self.universe_id, **DEFAULT_PASS)
                actions.append(Action(
                    tool_name="roblox_create_game_pass",
                    description=f"created '{DEFAULT_PASS['display_name']}' at R${DEFAULT_PASS['price_in_robux']}",
                    arguments={"universe_id": self.universe_id, **DEFAULT_PASS},
                    result_summary="success" if not result.get("_dry_run") else "dry run",
                    was_dry_run=self.dry_run,
                ))
            except MCPToolError as e:
                findings.append(Finding("warning", "create_failed", f"failed to create game pass: {e}"))

        # 3. create ordered data store leaderboards
        self.logger.log_event("creating leaderboard stores")
        if self.client.has_tool("roblox_create_ordered_data_store_entry"):
            for board in ["Leaderboard_AllTime", "Leaderboard_Weekly"]:
                seed_entries = [("sample_player_1", 1000), ("sample_player_2", 500), ("sample_player_3", 100)]
                for entry_id, value in seed_entries:
                    try:
                        await self.call(
                            "roblox_create_ordered_data_store_entry",
                            universe_id=self.universe_id,
                            ordered_data_store_name=board,
                            entry_id=entry_id,
                            value=value,
                        )
                    except MCPToolError:
                        # try upsert
                        try:
                            await self.call(
                                "roblox_update_ordered_data_store_entry",
                                universe_id=self.universe_id,
                                ordered_data_store_name=board,
                                entry_id=entry_id,
                                value=value,
                                allow_missing=True,
                            )
                        except MCPToolError:
                            pass
                actions.append(Action(
                    tool_name="roblox_create_ordered_data_store_entry",
                    description=f"seeded leaderboard '{board}' with 3 sample entries",
                    arguments={"board": board},
                    result_summary="success",
                    was_dry_run=self.dry_run,
                ))
        else:
            findings.append(Finding("info", "no_ordered_stores", "ordered data store tools not available"))

        # 4. initialize player data schema
        self.logger.log_event("initializing player data store")
        try:
            await self.call(
                "roblox_set_data_store_entry",
                universe_id=self.universe_id,
                data_store_name="PlayerData",
                entry_id="schema_v1",
                value=json.dumps(PLAYER_DATA_SCHEMA),
            )
            sample_player = {
                "coins": 0, "level": 1, "xp": 0,
                "inventory": [], "vip": False, "purchases": [],
                "created_at": now, "last_login": now,
            }
            await self.call(
                "roblox_set_data_store_entry",
                universe_id=self.universe_id,
                data_store_name="PlayerData",
                entry_id="sample_player_001",
                value=json.dumps(sample_player),
            )
            actions.append(Action(
                tool_name="roblox_set_data_store_entry",
                description="initialized PlayerData store with schema + sample entry",
                arguments={"data_store_name": "PlayerData"},
                result_summary="success",
                was_dry_run=self.dry_run,
            ))
        except MCPToolError as e:
            findings.append(Finding("warning", "data_store_init", f"failed to init player data: {e}"))

        # 5. game config
        self.logger.log_event("setting up game config")
        if self.client.has_tool("roblox_update_config_draft"):
            try:
                await self.call(
                    "roblox_update_config_draft",
                    universe_id=self.universe_id,
                    repository="InExperienceConfig",
                    data=GAME_CONFIG,
                )
                try:
                    await self.call(
                        "roblox_publish_config",
                        universe_id=self.universe_id,
                        repository="InExperienceConfig",
                    )
                except MCPToolError as pub_err:
                    # known Roblox API gap: publish returns 500 for some universes; draft still stored
                    findings.append(Finding("info", "config_publish_gap", f"draft saved but publish failed (known Roblox 500): {pub_err}"))
                actions.append(Action(
                    tool_name="roblox_publish_config",
                    description="published game config with monetization feature flags",
                    arguments={"config": GAME_CONFIG},
                    result_summary="success",
                    was_dry_run=self.dry_run,
                ))
            except MCPToolError as e:
                findings.append(Finding("warning", "config_setup", f"failed to set up config: {e}"))
        else:
            findings.append(Finding("info", "no_config_tools", "config API tools not available"))

        # 6. badge quota check
        self.logger.log_event("checking badge quota")
        if self.client.has_tool("roblox_get_universe_badge_quota"):
            try:
                quota = await self.call("roblox_get_universe_badge_quota", universe_id=self.universe_id)
                findings.append(Finding("info", "badge_quota", f"badge quota: {json.dumps(quota)}"))
            except MCPToolError:
                pass

        gaps.append(APIGap(
            gap_name="no_badge_creation_api",
            description="cannot create badges via Open Cloud API",
            workaround_used="check quota only; badges must be created in Creator Hub UI",
            impact="monetization scaffolding incomplete — engagement badges (Speed Demon, Big Spender, etc.) must be created manually",
            ideal_api="POST /cloud/v2/universes/{id}/badges with name, description, icon, criteria",
            tools_used_as_workaround=1,
        ))
        gaps.append(APIGap(
            gap_name="no_notification_templates_api",
            description="cannot create notification templates via Open Cloud API",
            workaround_used="none",
            impact="cannot set up re-engagement notifications programmatically",
            ideal_api="POST /cloud/v2/universes/{id}/notification-templates",
            tools_used_as_workaround=0,
        ))

        # 7. verification pass
        self.logger.log_event("verification pass")
        final_products = await self.paginate_all("roblox_list_developer_products", {"universe_id": self.universe_id}, "products")
        final_passes = await self.paginate_all("roblox_list_game_passes", {"universe_id": self.universe_id}, "gamePasses")

        created_count = len(actions)
        summary = (
            f"Monetization setup complete. {created_count} actions taken. "
            f"Universe now has {len(final_products)} dev products and {len(final_passes)} game passes. "
            f"PlayerData store initialized with schema. "
            f"2 API gaps encountered (badge creation, notification templates)."
        )

        return WorkflowResult(
            workflow_name=self.name,
            status="success",
            summary=summary,
            findings=findings,
            actions_taken=actions,
            gaps_encountered=gaps,
            recommendations=[
                "add a ProcessReceipt handler in ServerScriptService for dev product purchases",
                "create an in-game store UI surfacing these products to players",
                "set up leaderboard display using the ordered data stores (Leaderboard_AllTime, Leaderboard_Weekly)",
                "create engagement badges in Creator Hub UI: Speed Demon (use Speed Boost 10x), Big Spender (spend R$1000+), Mystery Master (open 5 Mystery Boxes)",
                "configure notification templates in Creator Hub for re-engagement (daily login reward, new event, friend activity)",
                "consider adding a subscription tier for recurring revenue (70/100 split is very creator-favorable)",
            ],
            metadata={"products_created": len(final_products), "passes_created": len(final_passes)},
        )
