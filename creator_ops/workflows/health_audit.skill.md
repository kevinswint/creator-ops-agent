---
name: experience-health-audit
description: comprehensive read-only inspection of a roblox experience across every available Open Cloud domain
---

## Parameters
- universe_id (required): target universe to audit
- place_id (required): target place within the universe
- dry_run (optional): no effect for this workflow (all operations are read-only)

## Required Tools

### Universe + Place (2)
- roblox_get_universe
- roblox_get_place

### Monetization (4)
- roblox_list_developer_products
- roblox_get_developer_product
- roblox_list_game_passes
- roblox_get_game_pass

### Standard Data Stores (4)
- roblox_list_data_stores
- roblox_list_data_store_entries
- roblox_get_data_store_entry
- roblox_list_data_store_entry_revisions

### Ordered Data Stores (1)
- roblox_list_ordered_data_store_entries

### Memory Stores (1)
- roblox_list_memory_store_sorted_map_items

### Configs (3)
- roblox_get_config
- roblox_get_config_draft
- roblox_list_config_revisions

### Badges (3)
- roblox_list_universe_badges
- roblox_get_badge
- roblox_get_universe_badge_quota

### Secrets (1)
- roblox_list_secrets

### User Restrictions (2)
- roblox_list_user_restrictions
- roblox_list_user_restriction_logs

### Assets (1)
- roblox_get_user_asset_quota

## Procedure

### Phase 1: Universe + Place Metadata
1. [deterministic] fetch universe metadata via roblox_get_universe
2. [deterministic] fetch place metadata via roblox_get_place
3. [latent] evaluate description quality, platform flags, visibility settings

### Phase 2: Monetization Check
4. [deterministic] paginate all developer products
5. [deterministic] paginate all game passes
6. [latent] analyze naming conventions, description presence, price distribution, for_sale status

### Phase 3: Data Store Scan
7. [deterministic] list all standard data stores
8. [deterministic] for each store: list entries, sample up to 10 for inspection
9. [latent] analyze entry sizes, key naming patterns, null/empty values, revision counts

### Phase 4: Ordered + Memory Stores
10. [deterministic] attempt to read known ordered store patterns
11. [deterministic] attempt to read known sorted map names
12. [latent] check for zero/negative values, expired items

### Phase 5: Config + Badges + Secrets + Restrictions
13. [deterministic] read published config and draft, list revisions
14. [deterministic] list badges, check quota
15. [deterministic] list secrets (metadata only)
16. [deterministic] list user restrictions and audit log
17. [latent] flag unpublished drafts, disabled badges, empty secrets, restriction patterns

### Phase 6: Scoring + Report
18. [latent] compute health score 0-100, build recommendations
19. [deterministic] generate REPORT.md and actions.json

## Output Format
- REPORT.md: health score, findings by severity, API gaps, recommendations
- actions.json: full action log of every tool call
- summary: "Health score: X/100. N findings. M domains unchecked (no API)."
