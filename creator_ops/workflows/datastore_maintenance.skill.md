---
name: data-store-maintenance
description: scan all three state surfaces (standard, ordered, memory), identify anomalies, offer cleanup
---

## Parameters
- universe_id (required): target universe
- place_id (required): target place
- dry_run (optional): report anomalies without deleting entries

## Required Tools

### Standard Data Stores (5)
- roblox_list_data_stores
- roblox_list_data_store_entries
- roblox_get_data_store_entry
- roblox_delete_data_store_entry
- roblox_list_data_store_entry_revisions

### Ordered Data Stores (3)
- roblox_list_ordered_data_store_entries
- roblox_get_ordered_data_store_entry
- roblox_delete_ordered_data_store_entry

### Memory Stores (3)
- roblox_list_memory_store_sorted_map_items
- roblox_get_memory_store_sorted_map_item
- roblox_memory_store_queue_read

### Universe (1)
- roblox_get_universe

## Procedure

### Phase 1: Standard Data Stores
1. [deterministic] list all data stores (paginate up to 50)
2. [deterministic] for each store: list entries (up to 200)
3. [deterministic] sample 20 entries per store: fetch full value
4. [latent] analyze entry sizes (warn >500KB, critical >4MB)
5. [latent] analyze key naming patterns, detect outliers
6. [latent] detect near-duplicate keys (case-insensitive comparison)
7. [latent] identify counter patterns (single numeric values)
8. [deterministic] sample 3 entries for revision audit
9. [latent] flag high-revision entries (potential contention)

### Phase 2: Ordered Data Stores
10. [deterministic] scan known ordered store names (Leaderboard_*, Ranking_*)
11. [deterministic] list entries from discovered stores
12. [latent] check for zero-value, negative-value entries
13. [latent] verify sort order integrity

### Phase 3: Memory Stores
14. [deterministic] scan known sorted map names
15. [deterministic] attempt lightweight queue reads (known queue names)
16. [latent] check for stale/expired items (handle 404s gracefully — ephemerality is by design)

### Phase 4: Cleanup (non-dry-run)
17. [deterministic] delete empty/null standard data store entries
18. [deterministic] delete zero-value ordered data store entries
19. [deterministic] each deletion logged with before-state

### Phase 5: Report
20. [latent] build per-surface summary table
21. [latent] compile recommendations (naming, size, contention, migration to atomic ops)

## Output Format
- REPORT.md: per-surface summary, anomaly inventory, cleanup actions, recommendations
- actions.json: full action log including pre-delete state
- summary: "Scanned N stores. M anomalies found (X critical). K cleanups performed."
