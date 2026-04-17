---
name: monetization-setup-wizard
description: one-command monetization scaffolding for a roblox experience — products, passes, leaderboards, config, data schema
---

## Parameters
- universe_id (required): target universe
- place_id (required): target place
- dry_run (optional): log all actions without executing writes

## Required Tools

### Monetization (4)
- roblox_list_developer_products
- roblox_create_developer_product
- roblox_list_game_passes
- roblox_create_game_pass

### Data Stores (1)
- roblox_set_data_store_entry

### Ordered Data Stores (2)
- roblox_create_ordered_data_store_entry
- roblox_update_ordered_data_store_entry

### Configs (2)
- roblox_update_config_draft
- roblox_publish_config

### Badges (1)
- roblox_get_universe_badge_quota

### Universe (1)
- roblox_get_universe

## Procedure

### Phase 1: Pre-check
1. [deterministic] verify universe exists
2. [deterministic] list existing products and passes
3. [latent] identify name collisions, decide which items to skip

### Phase 2: Create Developer Products
4. [deterministic] create "Speed Boost" at R$75
5. [deterministic] create "Mystery Box" at R$150
6. [deterministic] create "Premium Currency 500" at R$500
7. [latent] skip any that already exist by name

### Phase 3: Create Game Pass
8. [deterministic] create "VIP Access" at R$499, for_sale=true

### Phase 4: Create Leaderboards
9. [deterministic] seed Leaderboard_AllTime ordered store with sample entries
10. [deterministic] seed Leaderboard_Weekly ordered store with sample entries

### Phase 5: Initialize Player Data
11. [deterministic] write schema_v1 entry to PlayerData store
12. [deterministic] write sample_player_001 entry

### Phase 6: Configure Game
13. [deterministic] update config draft with monetization feature flags
14. [deterministic] publish config

### Phase 7: Badge + Verification
15. [deterministic] check badge creation quota
16. [deterministic] read back all created items
17. [latent] compile report with created items and next-step recommendations

## Output Format
- REPORT.md: actions taken, items created, badge/notification gaps, recommendations
- actions.json: full action log
- summary: "Created N products, M passes. PlayerData initialized. Config published."
