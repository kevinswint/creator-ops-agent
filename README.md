# creator-ops-agent

autonomous creator operations agent for roblox open cloud. connects to the
[OpenCloud MCP server](https://github.com/kevinswint/roblox-opencloud-mcp-server)
via stdio and runs structured workflows against real roblox experiences.

this is build D of the creator hub pre-start artifacts. the agent demonstrates
what autonomous creator operations look like when the tooling exists, and more
importantly, documents where the tooling doesn't exist yet.

## what it does

4 workflows, each targeting a different category of creator operation:

| workflow | what it does | write ops? |
|----------|-------------|------------|
| `health-audit` | comprehensive read-only audit across all 18 API domains | no |
| `monetization-setup` | one-command monetization scaffolding (products, passes, leaderboards, config) | yes |
| `datastore-maintenance` | scan all state surfaces, find anomalies, offer cleanup | cleanup only |
| `price-experiment` | A/B/C price test with synthetic data and gap documentation | yes |

every workflow produces:
- **REPORT.md** — structured findings, actions, gaps, recommendations
- **actions.json** — every MCP tool call with timing and status
- **a summary** suitable for including in a higher-level report

## quickstart

```bash
# 1. prerequisites
# python 3.10+ (tested with 3.11)
# the opencloud MCP server built and ready:
cd ~/Development/roblox-opencloud-mcp-server && npm run build

# 2. install
cd creator-ops-agent
pip install mcp>=1.6.0

# 3. set API key
export ROBLOX_API_KEY=your_key_here

# 4. seed the sandbox (idempotent)
python agent.py --workflow=health-audit --universe=10028140802 --place=74561430818448 --dry-run
# (or run seed.py to provision test content first)

# 5. run a workflow
python agent.py --workflow=health-audit --universe=10028140802 --place=74561430818448
```

## usage

```bash
python agent.py \
    --workflow=WORKFLOW_NAME \
    --universe=UNIVERSE_ID \
    --place=PLACE_ID \
    [--dry-run] \
    [--output-dir=./output] \
    [--verbose] \
    [--server-path=/path/to/dist/index.js]
```

### workflows

**health-audit** — reads every available domain: universe/place metadata, dev products,
game passes, data stores (standard + ordered + memory), configs, badges, secrets,
user restrictions. produces a 0-100 health score and flags issues by severity.
documents which domains can't be checked (analytics, error logs, experiments, server
performance) because no Open Cloud APIs exist.

**monetization-setup** — given a universe, creates: 3 dev products at market prices,
1 VIP game pass, ordered data stores for leaderboards, player data schema, game config
with feature flags. checks for duplicates before creating. reports what was created and
what still needs manual setup (badges, notification templates).

**datastore-maintenance** — scans standard data stores, ordered data stores, and memory
stores. identifies oversized entries, empty values, naming inconsistencies, near-duplicates,
high-contention keys. in non-dry-run mode, cleans up empty entries. documents that memory
store queues and sorted maps can't be discovered by name (no list API).

**price-experiment** — the showcase workflow. designs a 3-variant price test, builds
monitoring infrastructure across 5 tool surfaces (ordered stores for counters, memory store
queues for event streaming, memory store sorted maps for revenue tracking, standard stores
for durable state, messaging for pub/sub). runs with synthetic data because no Analytics
API exists. checks at runtime whether `roblox_update_developer_product` exists and handles
both paths (update vs. create-new-products workaround). the report leads with the gap
headline and includes a "what this would look like with a real API" section.

### dry-run mode

`--dry-run` executes all read operations normally but logs write operations without
executing them. useful for previewing what a workflow would do.

### output

reports go to `./output/` by default (override with `--output-dir`). each run produces
two files:
- `{workflow}_{timestamp}_REPORT.md`
- `{workflow}_{timestamp}_actions.json`

## seed script

`seed.py` provisions the sandbox universe with test content so workflows have
something to work with. it's idempotent — safe to run multiple times.

```bash
ROBLOX_API_KEY=your_key python seed.py
```

creates:
- 3 dev products, 1 game pass
- data stores with sample player data and intentional anomalies
- ordered data stores for leaderboards
- memory store entries (with 1-hour TTLs)
- published game config

## architecture

```
creator-ops-agent/
  agent.py                     # CLI
  seed.py                      # sandbox provisioning
  creator_ops/
    client.py                  # MCP client (stdio, rate limiting, retries)
    base_workflow.py           # abstract base (lifecycle, dry-run, pagination)
    workflows/
      health_audit.py          # + health_audit.skill.md
      monetization_setup.py    # + monetization_setup.skill.md
      datastore_maintenance.py # + datastore_maintenance.skill.md
      price_experiment.py      # + price_experiment.skill.md
```

the agent spawns the MCP server as a subprocess via stdio transport.
on connect, it calls `list_tools()` to discover available tools and validates
each workflow's requirements against what's actually available. this means
workflows degrade gracefully if tools are missing.

## skill files

each workflow has a companion `.skill.md` that documents its procedure using
`[deterministic]` and `[latent]` step annotations. this format is shared with
build E (copilot skills) — a copilot could load these skills and run them
interactively instead of autonomously.

## the strategic artifact

the real deliverable isn't the agent code. it's:
- [GAPS_ENCOUNTERED.md](GAPS_ENCOUNTERED.md) — every API gap hit during real runs
- the price experiment report showing what monitoring looks like with workarounds
- the health audit showing which domains can't be checked at all

these documents answer: "what would Roblox need to build for autonomous creator
operations to be first-class?" — written from direct experience, not theory.

## MCP server

this agent targets the OpenCloud MCP server at
`~/Development/roblox-opencloud-mcp-server/` (96 tools, 18 domains).
see that repo's README for the full tool index and LIMITATIONS.md for the
gap analysis.
