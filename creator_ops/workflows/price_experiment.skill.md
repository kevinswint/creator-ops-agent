---
name: price-experiment
description: A/B/C price test using synthetic data — demonstrates the monitoring workflow shape and documents API gaps
---

## Parameters
- universe_id (required): target universe
- place_id (required): target place
- dry_run (optional): simulate without writing data or changing prices

## Required Tools

### Monetization (3-4)
- roblox_list_developer_products
- roblox_get_developer_product
- roblox_create_developer_product (only if update tool absent)
- roblox_update_developer_product (if available — checked at runtime)

### Standard Data Stores (2)
- roblox_set_data_store_entry
- roblox_get_data_store_entry

### Ordered Data Stores (3)
- roblox_create_ordered_data_store_entry
- roblox_update_ordered_data_store_entry
- roblox_increment_ordered_data_store_entry

### Memory Stores (3)
- roblox_create_memory_store_sorted_map_item
- roblox_update_memory_store_sorted_map_item
- roblox_memory_store_queue_add

### Messaging (1)
- roblox_publish_message

### Luau Execution (1)
- roblox_execute_luau (beta — handled gracefully if unavailable)

### Universe (1)
- roblox_get_universe

## Procedure

### Phase 1: Setup (dual-path)
1. [deterministic] list developer products, select target
2. [latent] design 3 price variants: -25%, original, +25% (rounded to nearest R$5)
3. [deterministic] check if roblox_update_developer_product exists
4. [deterministic] IF EXISTS: record original price for rollback
5. [deterministic] IF NOT EXISTS: create 3 new products as variant proxies, record gap

### Phase 2: Initialize Monitoring Infrastructure
6. [deterministic] write experiment config to PriceExperiment data store
7. [deterministic] create purchase counters in PriceExp_PurchaseCounts ordered store
8. [deterministic] create revenue tracker entries in PriceExp_Revenue memory store sorted map
9. [deterministic] publish experiment start event via messaging
10. [deterministic] attempt Luau execution health check (record gap if beta API fails)

### Phase 3: Run Experiment (3 variants x 6 rounds)
11. [deterministic] for each variant: set price (if update tool exists)
12. [latent] simulate purchase behavior using price elasticity model
13. [deterministic] for each round: write synthetic metrics to data store
14. [deterministic] for each round: increment purchase counter in ordered store (atomic)
15. [deterministic] for each round: update revenue tracker in memory store sorted map
16. [deterministic] for each round: enqueue event to memory store queue
17. [deterministic] wait POLL_INTERVAL between rounds

### Phase 4: Analyze
18. [deterministic] read all round data from data store
19. [deterministic] read ordered store (sorted by purchase count)
20. [deterministic] read memory store sorted map (sorted by revenue)
21. [latent] compute per-variant: conversion rate, revenue proxy, variance
22. [latent] select winner by highest revenue proxy

### Phase 5: Finalize
23. [deterministic] set winning price (if update tool exists)
24. [deterministic] publish experiment complete event
25. [deterministic] write final results to data store

### Phase 6: Report
26. [latent] lead with: "THIS EXPERIMENT USED SYNTHETIC DATA"
27. [latent] include "what this would look like with a real API" section
28. [latent] enumerate all gaps with ideal API descriptions
29. [latent] note how many tools were used as workarounds vs. ideal API call count

## Output Format
- REPORT.md: headline gap statement, results table, winner, ideal workflow comparison, gap inventory
- actions.json: every tool call with timing
- summary: "Synthetic experiment. Winner: Variant X at R$Y. N API gaps encountered."
