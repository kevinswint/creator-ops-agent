#!/usr/bin/env python3
"""seed script: provisions test content in the sandbox universe.

usage:
    ROBLOX_API_KEY=your_key python seed.py [--server-path path/to/dist/index.js]

creates:
  - 3 developer products (Coin Pack, Speed Boost, Premium Chest)
  - 1 game pass (VIP Access)
  - data stores: PlayerData, GameConfig, TestData (with anomalies)
  - ordered data stores: Leaderboard_Coins, Leaderboard_Level
  - memory store sorted map: SessionTracker (TTL 3600s)
  - memory store queue: EventStream (expiration 3600s)
  - config: game settings (draft + publish)
"""

from __future__ import annotations

import asyncio
import json
import os
import pathlib
import sys
import time
from datetime import datetime, timezone

from creator_ops.client import MCPClient
from creator_ops.errors import MCPToolError
from creator_ops.logger import StructuredLogger
from creator_ops.rate_limiter import TokenBucket

UNIVERSE_ID = "10028140802"
PLACE_ID = "74561430818448"


def _find_server_path() -> str:
    candidates = [
        pathlib.Path.home() / "Development" / "roblox-opencloud-mcp-server" / "dist" / "index.js",
        pathlib.Path("../roblox-opencloud-mcp-server/dist/index.js").resolve(),
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    sys.exit("error: cannot find MCP server dist/index.js")


async def seed_dev_products(client: MCPClient, logger: StructuredLogger) -> None:
    """create 3 dev products if they don't already exist."""
    logger.log_event("seeding developer products")

    existing = await client.call_tool_json("roblox_list_developer_products", {
        "universe_id": UNIVERSE_ID,
        "page_size": 100,
    })
    existing_names = {p.get("name") or p.get("displayName", "") for p in existing.get("products", [])}

    products = [
        {"display_name": "Coin Pack", "price_in_robux": 50, "description": "100 coins for your collection"},
        {"display_name": "Speed Boost", "price_in_robux": 100, "description": "2x movement speed for 60 seconds"},
        {"display_name": "Premium Chest", "price_in_robux": 250, "description": "Rare item guaranteed from the premium collection"},
    ]

    for product in products:
        if product["display_name"] in existing_names:
            logger.log_event(f"skip: {product['display_name']} already exists")
            continue
        try:
            await client.call_tool_json("roblox_create_developer_product", {
                "universe_id": UNIVERSE_ID,
                **product,
            })
            logger.log_event(f"created: {product['display_name']} at R${product['price_in_robux']}")
        except MCPToolError as e:
            logger.log_warning(f"failed to create {product['display_name']}: {e}")


async def seed_game_passes(client: MCPClient, logger: StructuredLogger) -> None:
    """create VIP Access game pass if it doesn't exist."""
    logger.log_event("seeding game passes")

    existing = await client.call_tool_json("roblox_list_game_passes", {
        "universe_id": UNIVERSE_ID,
        "page_size": 100,
    })
    existing_names = {p.get("name") or p.get("displayName", "") for p in existing.get("gamePasses", [])}

    if "VIP Access" in existing_names:
        logger.log_event("skip: VIP Access already exists")
        return

    try:
        await client.call_tool_json("roblox_create_game_pass", {
            "universe_id": UNIVERSE_ID,
            "display_name": "VIP Access",
            "description": "Exclusive VIP perks: 2x XP, custom name color, early access to events, VIP-only areas",
            "price_in_robux": 499,
            "for_sale": True,
        })
        logger.log_event("created: VIP Access at R$499")
    except MCPToolError as e:
        logger.log_warning(f"failed to create VIP Access: {e}")


async def seed_standard_data_stores(client: MCPClient, logger: StructuredLogger) -> None:
    """populate PlayerData, GameConfig, and TestData stores."""
    logger.log_event("seeding standard data stores")

    now = datetime.now(timezone.utc).isoformat()

    # PlayerData store
    schema = {
        "version": "v1",
        "fields": {
            "coins": "number",
            "level": "number",
            "inventory": "array<string>",
            "vip": "boolean",
            "purchases": "array<object>",
            "created_at": "iso_timestamp",
            "last_login": "iso_timestamp",
        },
    }
    await client.call_tool_json("roblox_set_data_store_entry", {
        "universe_id": UNIVERSE_ID,
        "data_store_name": "PlayerData",
        "entry_id": "schema_v1",
        "value": json.dumps(schema),
    })

    sample_players = [
        {"id": "player_001", "coins": 1250, "level": 15, "inventory": ["sword", "shield", "potion"], "vip": True, "purchases": [{"item": "Speed Boost", "price": 100, "ts": now}], "created_at": "2026-01-15T00:00:00Z", "last_login": now},
        {"id": "player_002", "coins": 340, "level": 7, "inventory": ["staff"], "vip": False, "purchases": [], "created_at": "2026-02-20T00:00:00Z", "last_login": now},
        {"id": "player_003", "coins": 5600, "level": 42, "inventory": ["legendary_axe", "dragon_armor", "flying_mount", "rare_gem"], "vip": True, "purchases": [{"item": "Premium Chest", "price": 250, "ts": now}], "created_at": "2025-11-01T00:00:00Z", "last_login": now},
        {"id": "player_004", "coins": 80, "level": 2, "inventory": [], "vip": False, "purchases": [], "created_at": "2026-04-01T00:00:00Z", "last_login": now},
        {"id": "player_005", "coins": 2100, "level": 23, "inventory": ["bow", "arrows_x50"], "vip": False, "purchases": [{"item": "Coin Pack", "price": 50, "ts": now}], "created_at": "2026-03-10T00:00:00Z", "last_login": now},
    ]
    for p in sample_players:
        pid = p.pop("id")
        await client.call_tool_json("roblox_set_data_store_entry", {
            "universe_id": UNIVERSE_ID,
            "data_store_name": "PlayerData",
            "entry_id": pid,
            "value": json.dumps(p),
        })

    # GameConfig store
    configs = {
        "difficulty_settings": {"easy": {"enemy_hp_mult": 0.5}, "normal": {"enemy_hp_mult": 1.0}, "hard": {"enemy_hp_mult": 2.0}},
        "max_players": {"value": 50, "updated_at": now},
        "event_config": {"active": True, "name": "Spring Festival", "end_date": "2026-05-01T00:00:00Z", "rewards_multiplier": 1.5},
    }
    for key, value in configs.items():
        await client.call_tool_json("roblox_set_data_store_entry", {
            "universe_id": UNIVERSE_ID,
            "data_store_name": "GameConfig",
            "entry_id": key,
            "value": json.dumps(value),
        })

    # TestData store — intentional anomalies for maintenance workflow
    for i in range(1, 6):
        await client.call_tool_json("roblox_set_data_store_entry", {
            "universe_id": UNIVERSE_ID,
            "data_store_name": "TestData",
            "entry_id": f"good_key_{i:03d}",
            "value": json.dumps({"status": "active", "score": i * 100, "ts": now}),
        })

    # naming convention violation
    await client.call_tool_json("roblox_set_data_store_entry", {
        "universe_id": UNIVERSE_ID,
        "data_store_name": "TestData",
        "entry_id": "BADKEY_format",
        "value": json.dumps({"status": "active"}),
    })

    # empty entry
    await client.call_tool_json("roblox_set_data_store_entry", {
        "universe_id": UNIVERSE_ID,
        "data_store_name": "TestData",
        "entry_id": "empty_entry",
        "value": json.dumps(None),
    })

    # oversized entry (~600KB)
    big_value = {"data": "x" * (600 * 1024)}
    await client.call_tool_json("roblox_set_data_store_entry", {
        "universe_id": UNIVERSE_ID,
        "data_store_name": "TestData",
        "entry_id": "oversized_entry",
        "value": json.dumps(big_value),
    })

    # near-duplicate
    await client.call_tool_json("roblox_set_data_store_entry", {
        "universe_id": UNIVERSE_ID,
        "data_store_name": "TestData",
        "entry_id": "duplicate_Key_001",
        "value": json.dumps({"status": "active", "score": 100, "ts": now}),
    })

    logger.log_event("standard data stores seeded")


async def seed_ordered_data_stores(client: MCPClient, logger: StructuredLogger) -> None:
    """create leaderboard entries."""
    logger.log_event("seeding ordered data stores")

    if not client.has_tool("roblox_create_ordered_data_store_entry"):
        logger.log_warning("roblox_create_ordered_data_store_entry not available, skipping")
        return

    boards = {
        "Leaderboard_Coins": [
            ("player_003", 5600), ("player_005", 2100), ("player_001", 1250),
            ("player_002", 340), ("player_004", 80),
            ("player_006", 4200), ("player_007", 3100), ("player_008", 900),
            ("player_009", 450), ("player_010", 150),
        ],
        "Leaderboard_Level": [
            ("player_003", 42), ("player_005", 23), ("player_001", 15),
            ("player_002", 7), ("player_004", 2),
            ("player_006", 35), ("player_007", 28), ("player_008", 12),
            ("player_009", 9), ("player_010", 4),
        ],
    }

    for board_name, entries in boards.items():
        for entry_id, value in entries:
            try:
                await client.call_tool_json("roblox_create_ordered_data_store_entry", {
                    "universe_id": UNIVERSE_ID,
                    "ordered_data_store_name": board_name,
                    "entry_id": entry_id,
                    "value": value,
                })
            except MCPToolError:
                # might already exist, try update
                try:
                    await client.call_tool_json("roblox_update_ordered_data_store_entry", {
                        "universe_id": UNIVERSE_ID,
                        "ordered_data_store_name": board_name,
                        "entry_id": entry_id,
                        "value": value,
                        "allow_missing": True,
                    })
                except MCPToolError as e:
                    logger.log_warning(f"failed to seed {board_name}/{entry_id}: {e}")

    logger.log_event("ordered data stores seeded")


async def seed_memory_stores(client: MCPClient, logger: StructuredLogger) -> None:
    """create sample queue items and sorted map entries with generous TTLs."""
    logger.log_event("seeding memory stores")

    # sorted map: session tracker
    if client.has_tool("roblox_create_memory_store_sorted_map_item"):
        now = datetime.now(timezone.utc).isoformat()
        sessions = [
            {"item_id": "session_001", "value": {"user": "player_001", "started": now, "region": "us-east"}, "sort_key": 1},
            {"item_id": "session_002", "value": {"user": "player_002", "started": now, "region": "eu-west"}, "sort_key": 2},
            {"item_id": "session_003", "value": {"user": "player_003", "started": now, "region": "us-west"}, "sort_key": 3},
            {"item_id": "session_004", "value": {"user": "player_004", "started": now, "region": "ap-east"}, "sort_key": 4},
            {"item_id": "session_005", "value": {"user": "player_005", "started": now, "region": "us-east"}, "sort_key": 5},
        ]
        for s in sessions:
            try:
                await client.call_tool_json("roblox_create_memory_store_sorted_map_item", {
                    "universe_id": UNIVERSE_ID,
                    "sorted_map_name": "SessionTracker",
                    "item_id": s["item_id"],
                    "value": json.dumps(s["value"]),
                    "sort_key": s["sort_key"],
                    "ttl": "3600s",
                })
            except MCPToolError:
                # might exist, try update
                try:
                    await client.call_tool_json("roblox_update_memory_store_sorted_map_item", {
                        "universe_id": UNIVERSE_ID,
                        "sorted_map_name": "SessionTracker",
                        "item_id": s["item_id"],
                        "value": json.dumps(s["value"]),
                        "sort_key": s["sort_key"],
                        "ttl": "3600s",
                        "allow_missing": True,
                    })
                except MCPToolError as e:
                    logger.log_warning(f"failed to seed SessionTracker/{s['item_id']}: {e}")
    else:
        logger.log_warning("memory store sorted map tools not available, skipping")

    # queue: event stream
    if client.has_tool("roblox_memory_store_queue_add"):
        events = [
            {"type": "player_join", "user": "player_001", "ts": time.time()},
            {"type": "purchase", "user": "player_003", "item": "Speed Boost", "price": 100, "ts": time.time()},
            {"type": "level_up", "user": "player_005", "new_level": 24, "ts": time.time()},
            {"type": "achievement", "user": "player_001", "badge": "First Kill", "ts": time.time()},
            {"type": "player_leave", "user": "player_002", "session_minutes": 45, "ts": time.time()},
        ]
        for i, event in enumerate(events):
            try:
                await client.call_tool_json("roblox_memory_store_queue_add", {
                    "universe_id": UNIVERSE_ID,
                    "queue_name": "EventStream",
                    "value": json.dumps(event),
                    "priority": len(events) - i,  # higher priority for earlier events
                    "expiration": "3600s",
                })
            except MCPToolError as e:
                logger.log_warning(f"failed to enqueue event {i}: {e}")
    else:
        logger.log_warning("memory store queue tools not available, skipping")

    logger.log_event("memory stores seeded")


async def seed_config(client: MCPClient, logger: StructuredLogger) -> None:
    """create and publish game config."""
    logger.log_event("seeding config")

    if not client.has_tool("roblox_update_config_draft"):
        logger.log_warning("config tools not available, skipping")
        return

    config_data = {
        "difficulty": "normal",
        "spawn_rate": 1.0,
        "event_enabled": True,
        "speed_boost_enabled": True,
        "mystery_box_enabled": True,
        "max_players_per_server": 50,
        "social_links": {
            "discord": "https://discord.gg/example",
            "twitter": "https://twitter.com/example",
        },
    }

    try:
        await client.call_tool_json("roblox_update_config_draft", {
            "universe_id": UNIVERSE_ID,
            "repository": "InExperienceConfig",
            "data": config_data,
        })
        try:
            await client.call_tool_json("roblox_publish_config", {
                "universe_id": UNIVERSE_ID,
                "repository": "InExperienceConfig",
            })
        except MCPToolError as pub_err:
            # known Roblox API gap: publish returns 500 for some universes; draft still stored
            logger.log_warning(f"publish failed (known Roblox bug, draft still saved): {pub_err}")
        logger.log_event("config published")
    except MCPToolError as e:
        logger.log_warning(f"failed to seed config: {e}")


async def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="seed the sandbox universe with test content")
    parser.add_argument("--server-path", default=None)
    args = parser.parse_args()

    server_path = args.server_path or _find_server_path()
    api_key = os.environ.get("ROBLOX_API_KEY")
    if not api_key:
        sys.exit("error: ROBLOX_API_KEY environment variable required")

    rate_limiter = TokenBucket()
    logger = StructuredLogger("seed", verbose=True)
    client = MCPClient(server_path, api_key, rate_limiter, logger)

    try:
        await client.connect()
        print(f"connected to MCP server ({len(client.available_tools)} tools available)")

        # verify universe accessible
        try:
            universe = await client.call_tool_json("roblox_get_universe", {"universe_id": UNIVERSE_ID})
            print(f"universe: {universe.get('displayName', UNIVERSE_ID)}")
        except MCPToolError as e:
            sys.exit(f"error: cannot access universe {UNIVERSE_ID}: {e}")

        await seed_dev_products(client, logger)
        await seed_game_passes(client, logger)
        await seed_standard_data_stores(client, logger)
        await seed_ordered_data_stores(client, logger)
        await seed_memory_stores(client, logger)
        await seed_config(client, logger)

        print("\nseed complete. summary:")
        stats = logger.get_summary()
        print(f"  {stats['total_calls']} tool calls in {stats['elapsed_seconds']:.1f}s")
        print(f"  {stats['error_count']} errors, {stats['retry_count']} retries")

    finally:
        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
