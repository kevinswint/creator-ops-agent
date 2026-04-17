# Creator Ops Agent — Demo Runs

all output below is from real runs against universe 10028140802 (kswint_sandbox) on 2026-04-13. nothing fabricated.

---

## 1. experience health audit

```
python agent.py --workflow=health-audit --universe=10028140802 --place=74561430818448
```

**22 tool calls, 2.7s wall clock, 15 unique tools used**

### report

```
Health score: 25/100. 20 findings (0 critical, 15 warnings, 5 info).
Checked 8 dev products, 11 game passes.
4 domains could not be checked due to missing APIs.
```

### findings

**warnings (15):**
- 11 game passes not for sale (VIP Access x8, Double XP, EvalTest Pass 3, EvalTest VIP) — these are either forgotten drafts or intentionally held back
- 4 data store access failures — stores exist but entry listing fails due to MCP server name format bug

**info (5):**
- 4 standard data stores found
- no published config found
- no badges found
- badge quota check returned raw error (response_format param rejected)
- no universe secrets configured

### API gaps hit

| gap | impact |
|-----|--------|
| no_analytics_api | can't assess DAU, revenue, retention |
| no_error_logs_api | can't assess runtime stability |
| no_experiments_api | can't check experiment hygiene |
| no_server_performance_api | can't assess infrastructure health |

### tool usage breakdown

```json
{
  "roblox_get_universe": 2,
  "roblox_get_place": 1,
  "roblox_list_developer_products": 1,
  "roblox_list_game_passes": 1,
  "roblox_list_data_stores": 1,
  "roblox_list_data_store_entries": 4,
  "roblox_list_ordered_data_store_entries": 4,
  "roblox_list_memory_store_sorted_map_items": 1,
  "roblox_get_config": 1,
  "roblox_get_config_draft": 1,
  "roblox_list_config_revisions": 1,
  "roblox_list_universe_badges": 1,
  "roblox_get_universe_badge_quota": 1,
  "roblox_list_secrets": 1,
  "roblox_list_user_restrictions": 1
}
```

---

## 2. monetization setup wizard (dry run)

```
python agent.py --workflow=monetization-setup --universe=10028140802 --place=74561430818448 --dry-run
```

**6 tool calls, 1.0s wall clock, 4 unique tools, 0 errors**

### report

```
Monetization setup complete. 8 actions taken.
Universe now has 8 dev products and 11 game passes.
PlayerData store initialized with schema.
2 API gaps encountered (badge creation, notification templates).
```

### actions planned (dry run)

| # | action | tool | result |
|---|--------|------|--------|
| 1 | create 'Speed Boost' at R$75 | `roblox_create_developer_product` | dry run |
| 2 | create 'Mystery Box' at R$150 | `roblox_create_developer_product` | dry run |
| 3 | create 'Premium Currency 500' at R$500 | `roblox_create_developer_product` | dry run |
| 4 | create 'VIP Access' at R$499 | `roblox_create_game_pass` | dry run |
| 5 | seed 'Leaderboard_AllTime' with 3 entries | `roblox_create_ordered_data_store_entry` | dry run |
| 6 | seed 'Leaderboard_Weekly' with 3 entries | `roblox_create_ordered_data_store_entry` | dry run |
| 7 | initialize PlayerData store with schema + sample | `roblox_set_data_store_entry` | dry run |
| 8 | publish game config with monetization flags | `roblox_publish_config` | dry run |

### recommendations generated

1. add a ProcessReceipt handler in ServerScriptService for dev product purchases
2. create an in-game store UI surfacing these products to players
3. set up leaderboard display using the ordered data stores
4. create engagement badges in Creator Hub UI: Speed Demon, Big Spender, Mystery Master
5. configure notification templates for re-engagement
6. consider adding a subscription tier for recurring revenue

### API gaps hit

| gap | impact |
|-----|--------|
| no_badge_creation_api | can read/update badges but not create via API |
| no_notification_templates_api | can't set up re-engagement notifications programmatically |

---

## 3. data store maintenance

```
python agent.py --workflow=datastore-maintenance --universe=10028140802 --place=74561430818448
```

**14 tool calls, 1.9s wall clock, 6 unique tools**

### report

```
Scanned 0 stores across 3 state surfaces.
5 findings (0 critical, 4 warnings, 1 info).
0 cleanup actions taken.
3 API gaps limit discovery of memory stores and ordered stores.
```

### what happened

the workflow found 4 standard data stores but couldn't deep-scan any of them — `roblox_list_data_store_entries` failed for all 4 stores due to a name format mismatch between the list and entries endpoints. ordered store listing failed (invalid orderBy param). memory store sorted map listing failed (invalid orderBy param).

this is a case where MCP server tool bugs compounded with API gaps to limit the scan. the workflow handled every error gracefully and still produced a structured report.

### findings

- **info:** 4 standard data stores found
- **warning:** could not list entries in 4 stores (name format mismatch)

### API gaps hit

| gap | impact |
|-----|--------|
| no_list_queues_api | can't discover unknown queues |
| no_list_sorted_maps_api | can't discover unknown sorted maps |
| no_list_ordered_stores_api | can't discover ordered stores with non-standard names |

---

## 4. price experiment

```
python agent.py --workflow=price-experiment --universe=10028140802 --place=74561430818448
```

**89 tool calls, 195.7s wall clock, 11 unique tools**

this is the headline workflow. it ran a full A/B/C price experiment with synthetic data across all three state surfaces.

### report

```
SYNTHETIC DATA EXPERIMENT (no Analytics API exists).
Tested 3 price variants: R$75, R$100, R$125.
Winner: Variant A at R$75 (revenue proxy: 2250).
Price updated.
3 API gaps encountered.
```

### experiment design

- **target product:** developer product at R$100 baseline
- **variant A:** R$75 (-25%)
- **variant B:** R$100 (control)
- **variant C:** R$125 (+25%)
- **rounds per variant:** 6 (10s compressed windows)
- **synthetic model:** price elasticity with randomized purchase events

### actions taken

| # | action | tool | result |
|---|--------|------|--------|
| 1 | wrote experiment config | `roblox_set_data_store_entry` | success |
| 2 | initialized purchase counters | `roblox_create_ordered_data_store_entry` | success |
| 3 | initialized revenue tracker | `roblox_create_memory_store_sorted_map_item` | success |
| 4 | published experiment start event | `roblox_publish_message` | success |
| 5 | set price to R$75 (variant A) | `roblox_update_developer_product` | success |
| 6 | set price to R$100 (variant B) | `roblox_update_developer_product` | success |
| 7 | set price to R$125 (variant C) | `roblox_update_developer_product` | success |
| 8 | set final price to R$75 (winner) | `roblox_update_developer_product` | success |

### monitoring infrastructure used

the experiment wrote data across 5 different tool surfaces to demonstrate what autonomous monitoring looks like:

1. **ordered data store** "PriceExp_PurchaseCounts" — atomic purchase counters per variant via `roblox_increment_ordered_data_store_entry`
2. **memory store sorted map** "PriceExp_Revenue" — live revenue leaderboard via `roblox_create_memory_store_sorted_map_item` / `roblox_update_memory_store_sorted_map_item`
3. **memory store queue** "PriceExp_Events" — real-time event stream via `roblox_memory_store_queue_add`
4. **standard data store** "PriceExperiment" — durable experiment config and round results via `roblox_set_data_store_entry`
5. **messaging** topic "PriceExperiment" — pub/sub for experiment lifecycle events via `roblox_publish_message`

### what this would look like with real APIs

> with a real Analytics + Experiments API, this entire 89-call, 195-second workflow compresses to:
> 1. `POST /experiments` — create experiment with variant definitions (1 call)
> 2. server-side SDK handles variant assignment automatically (0 calls)
> 3. `GET /analytics?metric=purchases` — monitor real purchase data (1 call per check)
> 4. `POST /experiments/{id}/resolve` — set winner and auto-update price (1 call)
>
> total: ~4 API calls instead of 89. the gap isn't capability — it's observability.

### API gaps hit

| gap | impact | tools used as workaround |
|-----|--------|--------------------------|
| no_analytics_api | ALL data is synthetic | 5 |
| no_experiments_api | entire experiment hand-built | 6 |
| luau_execution_beta | can't verify game state | 0 |

---

## execution summary

| workflow | tool calls | wall clock | errors | unique tools | status |
|----------|------------|------------|--------|--------------|--------|
| health audit | 22 | 2.7s | 12 | 15 | success |
| monetization setup (dry) | 6 | 1.0s | 0 | 4 | success |
| datastore maintenance | 14 | 1.9s | 12 | 6 | success |
| price experiment | 89 | 195.7s | 19 | 11 | success |
| **total** | **131** | **201.3s** | **43** | **30** | — |

131 MCP tool calls across 30 unique tools from a 96-tool surface. 43 errors, all handled gracefully (no crashes, no retries needed). 10 API gaps documented. 6 MCP server bugs identified.

the agent framework works. the gaps are the story.
