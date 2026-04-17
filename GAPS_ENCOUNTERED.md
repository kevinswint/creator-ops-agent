# API Gaps Encountered

every gap documented here was hit during real workflow runs against universe 10028140802 on 2026-04-13. this isn't a wishlist — it's what broke, what we worked around, and what Roblox needs to build.

---

## analytics & observability

### no analytics API

- **hit by:** health audit, price experiment
- **impact:** health audit cannot assess business performance (DAU, revenue, retention). price experiment cannot measure real purchase behavior — the entire experiment runs on synthetic data.
- **workaround (price experiment):** built monitoring infrastructure from scratch using 5 tools across 3 state surfaces:
  - ordered data stores for atomic purchase counters (`roblox_increment_ordered_data_store_entry`)
  - memory store sorted maps for live revenue tracking (`roblox_create_memory_store_sorted_map_item`)
  - memory store queues for event streaming (`roblox_memory_store_queue_add`)
  - standard data stores for durable round-by-round results (`roblox_set_data_store_entry`)
  - messaging for pub/sub event notifications (`roblox_publish_message`)
- **workaround (health audit):** none — just documented the gap
- **tools used as workaround:** 5+
- **ideal API:** `GET /cloud/v2/universes/{id}/analytics?metrics=dau,revenue,purchases,retention&period=7d&product_id={id}`
- **why it matters:** this is the single most impactful missing API. every creator needs to understand how their experience performs. the price experiment used 89 tool calls and 30+ tools to approximate what a single analytics endpoint would provide. the report's headline literally reads "THIS EXPERIMENT USED SYNTHETIC DATA" — that's the gap talking.

### no error logs API

- **hit by:** health audit
- **impact:** cannot assess runtime stability. a health audit that can't check error rates is fundamentally incomplete.
- **workaround:** none
- **tools used as workaround:** 0
- **ideal API:** `GET /cloud/v2/universes/{id}/error-logs?severity=error&limit=100&since=7d`

### no server performance API

- **hit by:** health audit
- **impact:** cannot assess infrastructure health (server crash rate, memory usage, heartbeat status)
- **workaround:** none
- **tools used as workaround:** 0
- **ideal API:** `GET /cloud/v2/universes/{id}/servers/performance`

---

## experimentation

### no experiments API

- **hit by:** price experiment, health audit
- **impact (price experiment):** every piece of experiment infrastructure had to be hand-built. variant assignment, metric tracking, winner selection, price rollout — all manual. the price experiment workflow is 400+ lines of Python replicating what a single "create experiment" call should do.
- **impact (health audit):** cannot check if experiments are running or stale
- **workaround:** built full experiment lifecycle from scratch:
  1. standard data store for experiment config and round results
  2. ordered data store for atomic purchase counters per variant
  3. memory store sorted map for live revenue leaderboard
  4. memory store queue for event streaming
  5. messaging service for start/complete notifications
  6. luau execution for server-side health checks (failed — see below)
- **tools used as workaround:** 6
- **ideal API:**
  ```
  POST /cloud/v2/universes/{id}/experiments
  {
    "variants": [{"name": "A", "price": 75}, {"name": "B", "price": 100}, {"name": "C", "price": 125}],
    "assignment": "random",
    "duration": "48h",
    "metric": "revenue",
    "auto_resolve": true
  }
  
  GET /cloud/v2/universes/{id}/experiments/{exp_id}/results
  POST /cloud/v2/universes/{id}/experiments/{exp_id}/resolve
  ```
- **why it matters:** experimentation is table stakes for any monetization strategy. the current tool surface has everything needed to *run* an experiment (update prices, track state, message servers) but nothing to *manage* one. the 4-call ideal flow vs. the 89-call workaround tells the story.

---

## state surface discovery

### no list ordered data stores API

- **hit by:** datastore maintenance, health audit
- **impact:** maintenance scan may miss ordered stores with non-standard names. must guess store names (tried "Leaderboard_Coins", "Leaderboard_Level", etc.)
- **workaround:** check known name patterns from seed data
- **tools used as workaround:** 1
- **ideal API:** `GET /cloud/v2/universes/{id}/ordered-data-stores`
- **note:** standard data stores have `roblox_list_data_stores` — ordered stores should too

### no list memory store queues API

- **hit by:** datastore maintenance
- **impact:** cannot discover unknown queues. maintenance relies entirely on knowing queue names in advance.
- **workaround:** check known queue names from seed data ("EventStream", "PriceExp_Events")
- **tools used as workaround:** 1
- **ideal API:** `GET /cloud/v2/universes/{id}/memory-store/queues`

### no list memory store sorted maps API

- **hit by:** datastore maintenance
- **impact:** cannot discover unknown sorted maps. same limitation as queues.
- **workaround:** check known map names from seed data ("SessionTracker", "PriceExp_Revenue")
- **tools used as workaround:** 1
- **ideal API:** `GET /cloud/v2/universes/{id}/memory-store/sorted-maps`

---

## badge & engagement

### no badge creation API

- **hit by:** monetization setup
- **impact:** monetization scaffolding is incomplete — engagement badges (Speed Demon, Big Spender, Mystery Master) must be created manually in Creator Hub UI. the agent can read and update badges but not create them.
- **workaround:** check quota via `roblox_get_universe_badge_quota`, recommend badge creation in report
- **tools used as workaround:** 1
- **ideal API:** `POST /cloud/v2/universes/{id}/badges` with name, description, icon, criteria

### no notification templates API

- **hit by:** monetization setup
- **impact:** cannot set up re-engagement notifications programmatically (daily login rewards, event announcements, friend activity alerts)
- **workaround:** none
- **tools used as workaround:** 0
- **ideal API:** `POST /cloud/v2/universes/{id}/notification-templates`

---

## luau execution (beta)

### luau execution unstable

- **hit by:** price experiment
- **impact:** cannot verify game state or player counts during experiment. attempted `roblox_execute_luau` to read server-side state — failed with path parsing errors.
- **workaround:** continued without server-side metrics
- **tools used as workaround:** 0
- **ideal API:** stable GA version of `roblox_execute_luau` with guaranteed uptime and clear error messages
- **error observed:** task creation sometimes succeeded but results couldn't be polled; path parameter parsing failures

---

## MCP server tool bugs (not API gaps, but blockers found during runs)

these aren't missing APIs — they're bugs in the MCP server's tool implementations that prevented full workflow execution.

### list_data_store_entries name format mismatch

- **hit by:** health audit, datastore maintenance
- **impact:** `roblox_list_data_stores` returns store objects, but the `name` field value doesn't work when passed to `roblox_list_data_store_entries`. all 4 standard data stores were found but none could be deep-scanned.
- **error:** `"Resource not found — Data store not found"` when using the name from list response
- **severity:** high — blocks all entry-level inspection

### ordered data store list entries sends invalid orderBy

- **hit by:** health audit, datastore maintenance
- **impact:** `roblox_list_ordered_data_store_entries` sends an `orderBy` parameter format the API rejects
- **error:** `"Invalid order by. It must be 'value', 'value desc', or no input"`
- **severity:** medium — blocks ordered store scanning (individual get/create/increment still work)

### memory store sorted map list sends invalid orderBy

- **hit by:** health audit, datastore maintenance
- **impact:** `roblox_list_memory_store_sorted_map_items` sends wrong format
- **error:** `"Valid values of orderBy are 'asc' and 'desc'"`
- **severity:** medium — blocks sorted map scanning (individual CRUD still works)

### memory store queue add missing 'data' field

- **hit by:** seed script
- **impact:** `roblox_memory_store_queue_add` sends `value` but API expects `data`
- **error:** `"The required field 'data' is missing"`
- **severity:** medium — blocks queue writes

### config endpoints reject 'default' repository name

- **hit by:** health audit, monetization setup, seed
- **impact:** `roblox_get_config`, `roblox_get_config_draft`, `roblox_list_config_revisions`, `roblox_update_config_draft`, `roblox_publish_config` all fail with repository="default"
- **error:** `"The value 'default' is not valid"`
- **root cause:** the `{repo}` path segment is a Roblox-side closed enum. only `InExperienceConfig` and `DataStoresConfig` are accepted (found by probing — not documented anywhere public).
- **fix:** MCP server now enforces the enum in `repositorySchema` (config.ts). agent updated to use `"InExperienceConfig"`.
- **severity:** medium — was blocking config inspection entirely. resolved.

### config publish returns 500 even with valid draft (Roblox bug)

- **hit by:** monetization setup (live mode), seed
- **impact:** `POST .../repositories/{repo}/publish` returns 500 with empty body, even after a valid draft has been written via PATCH. the draft persists and can be inspected via get/revisions, but cannot be promoted to the published config.
- **workaround:** treat publish failure as "draft saved, live unchanged" and surface as an info finding rather than an error. agent's monetization-setup catches MCPToolError from publish and records `config_publish_gap`.
- **severity:** high for live-publish workflows. downgraded to medium because draft writes still work — game servers that read the draft via get_config_draft (vs. published) can still pick up the changes.
- **filed for Roblox:** this is squarely in Roblox's court — the server is sending a valid body to the documented URL on a healthy universe.

### config update_config_draft body used wrong field name

- **hit by:** monetization setup (live mode), seed
- **impact:** MCP server was sending `{data: {...}}` in the PATCH body. Roblox API silently accepts it (200 OK) but stores nothing. GET draft afterward shows empty `entries: {}`.
- **root cause:** the API expects `{entries: {key: value}}` at the top level; each value gets auto-wrapped server-side as `{value: X, description: null}`.
- **fix:** MCP server config.ts now sends `{entries: params.data}` for both update and replace operations.
- **severity:** critical — every config write was a silent no-op. resolved.

### create_developer_product / create_game_pass used wrong multipart shape

- **hit by:** monetization setup (live mode), seed
- **impact:** server wrapped fields inside a `DeveloperProduct`/`GamePass` JSON blob part; API rejected with `"The Name field is required"` because it reads form fields directly from the multipart body, not from a wrapper JSON part.
- **fix:** MCP server now appends `Name`, `Description`, `PriceInRobux` (and `IsForSale`/`Price` for passes) as individual form fields.
- **severity:** critical — blocked all product/pass creation. resolved.

### badge quota rejects response_format parameter

- **hit by:** health audit, monetization setup
- **impact:** `roblox_get_universe_badge_quota` didn't accept the `response_format` parameter that `call_tool_json()` injects.
- **fix:** schema now includes `response_format`; response gets wrapped in an object so it satisfies MCP structuredContent validation (quota API returns a bare number).
- **severity:** low — resolved.

### developer product/game pass list returned `name` where server expected `displayName`

- **hit by:** all workflows
- **impact:** list endpoints' JSON returned `name` field; MCP markdown formatter and agent dedup logic both read `displayName` → saw empty strings → rendered "undefined" and allowed duplicate creation.
- **fix:** MCP server formatters and agent dedup lookups now read `name ?? displayName`. MCP list_data_stores also normalizes `id` → `name` for backward compat with agents that read `name`.
- **severity:** high — resolved.

### list_data_store_entries returns `entries` but agent read `keys`

- **hit by:** health audit, datastore maintenance
- **impact:** `paginate_all("roblox_list_data_store_entries", ..., "keys")` always got empty list; every data store read was reported as empty even when stores had entries.
- **fix:** agent workflows pass `"entries"` as the items_key.
- **severity:** high — resolved.

---

## summary

| category | gaps | tools used as workaround | ideal: tools needed |
|----------|------|--------------------------|---------------------|
| analytics & observability | 3 | 5+ | 1 each |
| experimentation | 1 | 6 | 3 |
| state surface discovery | 3 | 3 | 1 each |
| badge & engagement | 2 | 1 | 1 each |
| luau execution | 1 | 0 | 1 (GA) |
| **total** | **10** | **15+** | **10** |

plus 6 MCP server tool bugs that blocked full workflow execution independently of API gaps.

the pattern is clear: the **write and mutate** surface is strong (create products, set entries, publish messages, update prices — all work). the **read, discover, and observe** surface has massive holes. you can build a store but you can't see if anyone's buying. you can run an experiment but you can't measure it. you can create state across 3 surfaces but you can't list what exists in 2 of them.

the 96 tools in the MCP server cover 18 domains. the 10 missing APIs would unlock autonomous operations across all of them.
