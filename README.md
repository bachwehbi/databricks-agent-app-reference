# Databricks Agent App reference

A small, production-shaped template for running a pro-code agent on Databricks Apps. It packages an agent, a UI, and its database into one bundle, with a locked Python environment so deploys are reproducible.

What it gets right out of the box:

- Reproducible deploys, even though the Apps base image ships its own (unpinned) libraries.
- Fast, predictable startup using uv and an always-warm model endpoint.
- The app and its database deploy together as one bundle, so you can keep them in git and version them.

## Layout

```
databricks.yml         # one bundle: app + Lakebase instance, dev/aws/azure targets
src/                   # this whole folder is the app (source_code_path)
  pyproject.toml       # explicit, pinned deps + pinned Python (3.11, matches the Apps base image)
  uv.lock              # committed. pins the full transitive tree so every deploy is identical
  app.yaml             # app runtime: command + env (LLM endpoint, Lakebase instance name)
  app/
    main.py            # FastAPI: chat UI + /chat + /health
    agent.py           # the agent: one-hop chat over a served model, traced with MLflow
    db.py              # Lakebase via short-lived OAuth creds, falls back to in-process memory
```

## Reproducibility

The thing people get burned by: the Apps base image pre-installs packages, and if you don't pin yours you inherit whatever it ships. So:

1. Commit `uv.lock`. Your declared versions override the pre-installed ones, and the lock pins the whole transitive tree (versions + hashes). Same lock, same environment, every deploy.
2. Pin Python (`requires-python = ">=3.11,<3.12"`) to match the Apps base image.
3. Declare every import. Don't rely on a package being pre-installed.
4. Keep the app and Lakebase in one bundle, so `databricks bundle deploy` rebuilds the whole stack the same way in any workspace.

One thing the lock does not cover: the base OS image and system libraries (those are Databricks-managed). If you need bit-for-bit image immutability, you're waiting on bring-your-own-container, which isn't GA yet. For most agent apps, lock + bundle is enough.

## Startup and latency

uv installs the locked env faster than pip, and the gap grows with bigger dependency trees.

The agent calls an always-warm Foundation Model API endpoint, so there's no cold start on the model side. If you use a custom endpoint with scale-to-zero instead, the first request after it's been idle is slow because the endpoint has to start again (sometimes tens of seconds), while later requests are fast and stable. For production, keep at least one warm replica (`scale_to_zero=false`, `min_provisioned_concurrency>=1`) so there's no cold start.

## Deploy

Needs Databricks CLI 0.287.0 or newer (that's when Lakebase landed in bundles).

```bash
databricks bundle validate -t dev
databricks bundle deploy   -t dev      # creates the app + Lakebase instance
databricks bundle deploy   -t azure    # same definition, Azure workspace
```

Set your own workspace hosts in `databricks.yml` under `targets.*.workspace.host`.

Two things to know: deploying `database_instances` starts the instance right away and it bills from then on, and `database_instances` permissions are managed outside the bundle (API/CLI/SDK).

## Local dev

```bash
cd src
uv sync --frozen                       # install the exact locked env
uv run uvicorn app.main:app --reload   # http://127.0.0.1:8000, memory falls back to in-process
```

## Swapping the model

Set `LLM_ENDPOINT` in `src/app.yaml` to any chat endpoint: a Foundation Model API (`databricks-claude-haiku-4-5`, `databricks-gpt-5-nano`, ...) or your own custom agent endpoint. No code change.

## Note on Lakebase Autoscaling

This uses `database_instances` because it's the simplest. If you want Autoscaling with scale-to-zero, swap to `postgres_projects` / `postgres_branches` / `postgres_endpoints` (docs: "Manage Lakebase with Bundles"). Catch: `bundle destroy` won't fully tear a project down because read-write endpoints can't be deleted on their own, so you delete those with the CLI directly.
