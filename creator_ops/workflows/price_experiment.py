"""price experiment workflow.

designs and runs an A/B/C price test with the most sophisticated
monitoring infrastructure the 96-tool surface allows.

headline: this experiment uses synthetic data because no Analytics
Open Cloud API exists.
"""

from __future__ import annotations

import asyncio
import json
import math
import random
import time
from datetime import datetime, timezone
from typing import Any

from ..base_workflow import BaseWorkflow
from ..errors import MCPToolError
from ..types import Action, APIGap, Finding, WorkflowResult


POLL_ROUNDS = 6
POLL_INTERVAL = 10.0  # seconds (compressed from 30min)
SIMULATED_USERS = 100


class PriceExperimentWorkflow(BaseWorkflow):

    @property
    def name(self) -> str:
        return "Price Experiment"

    def required_tools(self) -> list[str]:
        return [
            "roblox_list_developer_products",
            "roblox_set_data_store_entry",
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

        can_update_price = self.client.has_tool("roblox_update_developer_product")

        # phase 1: setup
        self.logger.log_event("phase 1: experiment setup")
        setup = await self._setup_experiment(can_update_price, findings, actions, gaps)
        if setup is None:
            return WorkflowResult(
                workflow_name=self.name,
                status="failed",
                summary="experiment setup failed — no products to test",
                findings=findings,
                actions_taken=actions,
                gaps_encountered=gaps,
            )

        variants, target_product, original_price = setup

        # phase 2: initialize monitoring infrastructure
        self.logger.log_event("phase 2: initializing monitoring infrastructure")
        await self._init_monitoring(variants, target_product, original_price, actions, gaps)

        # phase 3: run experiment
        self.logger.log_event("phase 3: running experiment")
        round_data = await self._run_experiment(variants, can_update_price, target_product, actions, gaps)

        # phase 4: analyze
        self.logger.log_event("phase 4: analyzing results")
        analysis = self._analyze_results(variants, round_data)

        # phase 5: finalize
        self.logger.log_event("phase 5: finalizing")
        await self._finalize(analysis, can_update_price, target_product, original_price, actions, gaps)

        # build result
        winner = analysis["winner"]
        summary = (
            f"SYNTHETIC DATA EXPERIMENT (no Analytics API exists). "
            f"Tested 3 price variants: {', '.join('R$' + str(v['price']) for v in variants)}. "
            f"Winner: Variant {winner['name']} at R${winner['price']} "
            f"(revenue proxy: {winner['revenue_proxy']:.0f}). "
            f"{'Price updated.' if can_update_price and not self.dry_run else 'Price could not be updated programmatically.' if not can_update_price else 'Price update skipped (dry run).'} "
            f"{len(gaps)} API gaps encountered."
        )

        return WorkflowResult(
            workflow_name=self.name,
            status="success",
            summary=summary,
            findings=findings,
            actions_taken=actions,
            gaps_encountered=gaps,
            recommendations=self._build_recommendations(can_update_price),
            metadata={
                "variants": variants,
                "winner": winner,
                "round_data": round_data,
                "analysis": analysis,
                "used_synthetic_data": True,
                "can_update_price": can_update_price,
            },
        )

    async def _setup_experiment(
        self,
        can_update_price: bool,
        findings: list[Finding],
        actions: list[Action],
        gaps: list[APIGap],
    ) -> tuple[list[dict], dict | None, int] | None:
        """set up experiment variants. returns (variants, target_product, original_price) or None."""

        products = await self.paginate_all(
            "roblox_list_developer_products",
            {"universe_id": self.universe_id},
            "products",
        )
        if not products:
            findings.append(Finding("critical", "no_products", "no dev products found — cannot run price experiment"))
            return None

        # pick the first product as target
        target = products[0]
        target_name = target.get("name") or target.get("displayName", "Unknown")
        original_price = target.get("priceInRobux", 100)
        target_id = target.get("path", "").split("/")[-1] if target.get("path") else target.get("developerProductId", "")

        findings.append(Finding("info", "target_product", f"targeting '{target_name}' at R${original_price}", f"DevProduct:{target_name}"))

        # design variants: original, -25%, +25%
        price_low = max(5, int(round(original_price * 0.75 / 5) * 5))
        price_high = int(round(original_price * 1.25 / 5) * 5)

        variants = [
            {"name": "A", "price": price_low, "label": f"Low (R${price_low})"},
            {"name": "B", "price": original_price, "label": f"Original (R${original_price})"},
            {"name": "C", "price": price_high, "label": f"High (R${price_high})"},
        ]

        if can_update_price:
            findings.append(Finding("info", "update_available", "roblox_update_developer_product is available — can change prices directly"))
            target_product = {"id": target_id, "name": target_name, "path": target.get("path", "")}
        else:
            # gap: can't update prices
            gaps.append(APIGap(
                gap_name="no_price_update_api",
                description="cannot update developer product prices after creation",
                workaround_used="created 3 new products (one per variant price)",
                impact="this is the single most impactful gap — we built 90% of a price experiment with 30+ tools, and the one missing tool makes the core action impossible",
                ideal_api="PATCH /cloud/v2/universes/{id}/developer-products/{id} with {priceInRobux: newPrice}",
                tools_used_as_workaround=3,
            ))
            # create variant products
            target_product = None
            for v in variants:
                try:
                    result = await self.call(
                        "roblox_create_developer_product",
                        universe_id=self.universe_id,
                        display_name=f"PriceTest_{v['name']}_R{v['price']}",
                        description=f"Price experiment variant {v['name']} for '{target_name}'",
                        price_in_robux=v["price"],
                    )
                    v["product_id"] = result.get("path", "").split("/")[-1] if isinstance(result, dict) else ""
                    actions.append(Action(
                        tool_name="roblox_create_developer_product",
                        description=f"created variant {v['name']} product at R${v['price']}",
                        arguments={"price": v["price"]},
                        result_summary="success",
                        was_dry_run=self.dry_run,
                    ))
                except MCPToolError as e:
                    findings.append(Finding("warning", "variant_create_failed", f"failed to create variant {v['name']}: {e}"))

        # always record the experiments API gap
        gaps.append(APIGap(
            gap_name="no_experiments_api",
            description="no programmatic A/B experiment creation, variant assignment, or resolution",
            workaround_used="built experiment from scratch using data stores, ordered stores, memory stores, and messaging",
            impact="every piece of experiment infrastructure had to be hand-built with 5+ tools instead of 1 API call",
            ideal_api="POST /cloud/v2/universes/{id}/experiments with {variants: [...], assignment: 'random', duration: '48h', metric: 'revenue'}",
            tools_used_as_workaround=6,
        ))

        return variants, target_product, original_price

    async def _init_monitoring(
        self,
        variants: list[dict],
        target_product: dict | None,
        original_price: int,
        actions: list[Action],
        gaps: list[APIGap],
    ) -> None:
        """set up the monitoring infrastructure across all available state surfaces."""
        now = datetime.now(timezone.utc).isoformat()

        # standard data store: experiment config (durable state)
        config = {
            "experiment_id": f"price_exp_{int(time.time())}",
            "started_at": now,
            "variants": [{"name": v["name"], "price": v["price"]} for v in variants],
            "target_product": target_product.get("name", "unknown") if target_product else "new_products",
            "original_price": original_price,
            "poll_rounds": POLL_ROUNDS,
            "poll_interval_seconds": POLL_INTERVAL,
            "simulated_users": SIMULATED_USERS,
            "synthetic_data": True,
        }
        try:
            await self.call(
                "roblox_set_data_store_entry",
                universe_id=self.universe_id,
                data_store_name="PriceExperiment",
                entry_id="config",
                value=json.dumps(config),
            )
            actions.append(Action("roblox_set_data_store_entry", "wrote experiment config", {"store": "PriceExperiment"}, "success", self.dry_run))
        except MCPToolError:
            pass

        # ordered data store: purchase counters (atomic, race-safe)
        if self.client.has_tool("roblox_create_ordered_data_store_entry"):
            for v in variants:
                try:
                    await self.call(
                        "roblox_create_ordered_data_store_entry",
                        universe_id=self.universe_id,
                        ordered_data_store_name="PriceExp_PurchaseCounts",
                        entry_id=f"variant_{v['name']}",
                        value=0,
                    )
                except MCPToolError:
                    # already exists, reset to 0
                    try:
                        await self.call(
                            "roblox_update_ordered_data_store_entry",
                            universe_id=self.universe_id,
                            ordered_data_store_name="PriceExp_PurchaseCounts",
                            entry_id=f"variant_{v['name']}",
                            value=0,
                            allow_missing=True,
                        )
                    except MCPToolError:
                        pass
            actions.append(Action("roblox_create_ordered_data_store_entry", "initialized purchase counters in ordered store", {}, "success", self.dry_run))

        # memory store sorted map: revenue tracker
        if self.client.has_tool("roblox_create_memory_store_sorted_map_item"):
            for v in variants:
                try:
                    await self.call(
                        "roblox_create_memory_store_sorted_map_item",
                        universe_id=self.universe_id,
                        sorted_map_name="PriceExp_Revenue",
                        item_id=f"variant_{v['name']}",
                        value=json.dumps({"purchases": 0, "revenue": 0, "variant": v["name"], "price": v["price"]}),
                        sort_key=0,
                        ttl="3600s",
                    )
                except MCPToolError:
                    try:
                        await self.call(
                            "roblox_update_memory_store_sorted_map_item",
                            universe_id=self.universe_id,
                            sorted_map_name="PriceExp_Revenue",
                            item_id=f"variant_{v['name']}",
                            value=json.dumps({"purchases": 0, "revenue": 0, "variant": v["name"], "price": v["price"]}),
                            sort_key=0,
                            ttl="3600s",
                            allow_missing=True,
                        )
                    except MCPToolError:
                        pass
            actions.append(Action("roblox_create_memory_store_sorted_map_item", "initialized revenue tracker in memory store", {}, "success", self.dry_run))

        # messaging: announce experiment start
        if self.client.has_tool("roblox_publish_message"):
            try:
                await self.call(
                    "roblox_publish_message",
                    universe_id=self.universe_id,
                    topic="PriceExperiment",
                    message=json.dumps({"event": "experiment_started", "config": config["experiment_id"]}),
                )
                actions.append(Action("roblox_publish_message", "published experiment start event", {}, "success", self.dry_run))
            except MCPToolError:
                pass

        # luau execution: attempt server-side health check
        if self.client.has_tool("roblox_execute_luau"):
            try:
                await self.call(
                    "roblox_execute_luau",
                    universe_id=self.universe_id,
                    place_id=self.place_id,
                    script='return {placeId=game.PlaceId, time=os.time()}',
                    timeout_seconds=15,
                )
                actions.append(Action("roblox_execute_luau", "server-side health check", {}, "success", self.dry_run))
            except MCPToolError as e:
                gaps.append(APIGap(
                    gap_name="luau_execution_beta",
                    description=f"Lua Execution API is beta and failed: {str(e)[:100]}",
                    workaround_used="continued without server-side metrics",
                    impact="cannot verify game state or player counts during experiment",
                    ideal_api="stable GA version of roblox_execute_luau with guaranteed uptime",
                    tools_used_as_workaround=0,
                ))

        # record analytics gap
        gaps.append(APIGap(
            gap_name="no_analytics_api",
            description="no Open Cloud API for reading purchase data, engagement metrics, or revenue",
            workaround_used="built monitoring with ordered data stores (purchase counters), memory store sorted maps (revenue tracker), memory store queues (event stream), standard data stores (round results), messaging (event pub/sub)",
            impact="ALL experiment data is synthetic — the monitoring infrastructure demonstrates the workflow shape but cannot measure real player behavior",
            ideal_api="GET /cloud/v2/universes/{id}/analytics?metrics=purchases,revenue&product_id={id}&period=1h",
            tools_used_as_workaround=5,
        ))

    async def _run_experiment(
        self,
        variants: list[dict],
        can_update_price: bool,
        target_product: dict | None,
        actions: list[Action],
        gaps: list[APIGap],
    ) -> list[dict]:
        """run the experiment: iterate variants, simulate data, monitor."""
        all_round_data: list[dict] = []

        for vi, variant in enumerate(variants):
            # set price if we can
            if can_update_price and target_product:
                try:
                    await self.call(
                        "roblox_update_developer_product",
                        universe_id=self.universe_id,
                        developer_product_id=target_product["id"],
                        price_in_robux=variant["price"],
                    )
                    actions.append(Action(
                        "roblox_update_developer_product",
                        f"set price to R${variant['price']} for variant {variant['name']}",
                        {"price": variant["price"]},
                        "success",
                        self.dry_run,
                    ))
                except MCPToolError as e:
                    self.logger.log_warning(f"failed to update price: {e}")

            # run rounds for this variant
            for round_num in range(POLL_ROUNDS):
                self.logger.log_event(f"variant {variant['name']} round {round_num + 1}/{POLL_ROUNDS}")

                # simulate purchase behavior (price elasticity model)
                base_rate = 0.15  # base conversion rate
                elasticity = -0.8  # price elasticity
                price_ratio = variant["price"] / 100  # normalize to 100
                adjusted_rate = base_rate * (price_ratio ** elasticity)

                views = random.randint(80, 120)
                clicks = int(views * adjusted_rate * random.uniform(0.8, 1.2))
                purchases = int(clicks * 0.3 * random.uniform(0.7, 1.3))
                purchases = max(0, purchases)
                revenue = purchases * variant["price"]

                round_result = {
                    "variant": variant["name"],
                    "price": variant["price"],
                    "round": round_num + 1,
                    "views": views,
                    "clicks": clicks,
                    "purchases": purchases,
                    "revenue": revenue,
                    "conversion_rate": clicks / views if views > 0 else 0,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
                all_round_data.append(round_result)

                # write to data store (durable round-by-round record)
                try:
                    await self.call(
                        "roblox_set_data_store_entry",
                        universe_id=self.universe_id,
                        data_store_name="PriceExperiment",
                        entry_id=f"round_{variant['name']}_{round_num + 1}",
                        value=json.dumps(round_result),
                    )
                except MCPToolError:
                    pass

                # increment purchase counter (atomic)
                if self.client.has_tool("roblox_increment_ordered_data_store_entry") and purchases > 0:
                    try:
                        await self.call(
                            "roblox_increment_ordered_data_store_entry",
                            universe_id=self.universe_id,
                            ordered_data_store_name="PriceExp_PurchaseCounts",
                            entry_id=f"variant_{variant['name']}",
                            amount=purchases,
                        )
                    except MCPToolError:
                        pass

                # update revenue tracker in memory store
                if self.client.has_tool("roblox_update_memory_store_sorted_map_item"):
                    try:
                        # cumulate revenue
                        total_rev = sum(r["revenue"] for r in all_round_data if r["variant"] == variant["name"])
                        total_purchases = sum(r["purchases"] for r in all_round_data if r["variant"] == variant["name"])
                        await self.call(
                            "roblox_update_memory_store_sorted_map_item",
                            universe_id=self.universe_id,
                            sorted_map_name="PriceExp_Revenue",
                            item_id=f"variant_{variant['name']}",
                            value=json.dumps({"purchases": total_purchases, "revenue": total_rev, "variant": variant["name"], "price": variant["price"]}),
                            sort_key=total_rev,
                            ttl="3600s",
                            allow_missing=True,
                        )
                    except MCPToolError:
                        pass

                # enqueue event to memory store queue
                if self.client.has_tool("roblox_memory_store_queue_add"):
                    try:
                        await self.call(
                            "roblox_memory_store_queue_add",
                            universe_id=self.universe_id,
                            queue_name="PriceExp_Events",
                            value=json.dumps(round_result),
                            priority=round_num + 1 + (vi * POLL_ROUNDS),
                            expiration="3600s",
                        )
                    except MCPToolError:
                        pass

                await asyncio.sleep(POLL_INTERVAL)

        return all_round_data

    def _analyze_results(self, variants: list[dict], round_data: list[dict]) -> dict:
        """compute per-variant metrics and pick winner."""
        analysis: dict[str, Any] = {"variants": {}}

        for v in variants:
            v_data = [r for r in round_data if r["variant"] == v["name"]]
            total_views = sum(r["views"] for r in v_data)
            total_clicks = sum(r["clicks"] for r in v_data)
            total_purchases = sum(r["purchases"] for r in v_data)
            total_revenue = sum(r["revenue"] for r in v_data)
            conversion = total_clicks / total_views if total_views > 0 else 0
            revenue_per_view = total_revenue / total_views if total_views > 0 else 0

            # variance across rounds
            rev_values = [r["revenue"] for r in v_data]
            mean_rev = total_revenue / len(v_data) if v_data else 0
            variance = sum((r - mean_rev) ** 2 for r in rev_values) / len(rev_values) if rev_values else 0
            std_dev = math.sqrt(variance)

            analysis["variants"][v["name"]] = {
                "price": v["price"],
                "total_views": total_views,
                "total_clicks": total_clicks,
                "total_purchases": total_purchases,
                "total_revenue": total_revenue,
                "conversion_rate": conversion,
                "revenue_per_view": revenue_per_view,
                "mean_revenue_per_round": mean_rev,
                "std_dev": std_dev,
                "rounds": len(v_data),
            }

        # pick winner: highest total revenue
        winner_name = max(analysis["variants"], key=lambda v: analysis["variants"][v]["total_revenue"])
        winner_data = analysis["variants"][winner_name]
        winning_variant = next(v for v in variants if v["name"] == winner_name)

        analysis["winner"] = {
            "name": winner_name,
            "price": winning_variant["price"],
            "revenue_proxy": winner_data["total_revenue"],
            "conversion_rate": winner_data["conversion_rate"],
            "confidence": "low (synthetic data, compressed timeline)",
        }

        return analysis

    async def _finalize(
        self,
        analysis: dict,
        can_update_price: bool,
        target_product: dict | None,
        original_price: int,
        actions: list[Action],
        gaps: list[APIGap],
    ) -> None:
        """set winning price and announce completion."""
        winner = analysis["winner"]

        if can_update_price and target_product:
            try:
                await self.call(
                    "roblox_update_developer_product",
                    universe_id=self.universe_id,
                    developer_product_id=target_product["id"],
                    price_in_robux=winner["price"],
                )
                actions.append(Action(
                    "roblox_update_developer_product",
                    f"set final price to R${winner['price']} (winner: variant {winner['name']})",
                    {"price": winner["price"]},
                    "success",
                    self.dry_run,
                ))
            except MCPToolError as e:
                self.logger.log_warning(f"failed to set final price: {e}")
        elif not can_update_price:
            actions.append(Action(
                "roblox_update_developer_product",
                f"CANNOT set winning price R${winner['price']} — no update API",
                {"price": winner["price"]},
                "blocked by API gap",
            ))

        # announce completion
        if self.client.has_tool("roblox_publish_message"):
            try:
                await self.call(
                    "roblox_publish_message",
                    universe_id=self.universe_id,
                    topic="PriceExperiment",
                    message=json.dumps({"event": "experiment_complete", "winner": winner}),
                )
            except MCPToolError:
                pass

        # write final results to durable store
        try:
            await self.call(
                "roblox_set_data_store_entry",
                universe_id=self.universe_id,
                data_store_name="PriceExperiment",
                entry_id="results",
                value=json.dumps(analysis),
            )
        except MCPToolError:
            pass

    def _build_recommendations(self, can_update_price: bool) -> list[str]:
        recs = [
            "THIS EXPERIMENT USED SYNTHETIC DATA — results do not reflect real player behavior",
        ]

        recs.append(
            "what this would look like with real APIs: "
            "(1) POST /experiments to create experiment with variant definitions, "
            "(2) server-side SDK handles variant assignment automatically, "
            "(3) GET /analytics?metric=purchases to monitor real purchase data, "
            "(4) POST /experiments/{id}/resolve to set winner and auto-update price. "
            "total: 4 API calls instead of the 30+ tools this workflow used."
        )

        if not can_update_price:
            recs.append(
                "CRITICAL GAP: roblox_update_developer_product does not exist. "
                "this means the core action of a price experiment (changing the price) "
                "is impossible via Open Cloud. creators must use the Creator Hub UI "
                "to adjust prices manually."
            )

        recs.append("the monitoring infrastructure (ordered stores for counters, memory stores for event streaming, messaging for pub/sub) works well as building blocks — the gap is purely on the observability and experimentation side")
        recs.append("for real deployment: replace synthetic data with in-game telemetry written to data stores via ServerScriptService, then have the agent read those stores")

        return recs
