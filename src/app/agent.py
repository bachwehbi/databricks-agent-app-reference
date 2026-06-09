"""Pro-code agent: a single-hop chat agent over a Databricks-served model.

Demonstrates the code-first path (not no-code Agent Bricks):
- the LLM is any Model Serving / FM API endpoint (swap via env, no lock-in)
- MLflow tracing is on from the first call (agent-ops day one, Q5)
- auth is the App's service principal via the Databricks SDK (no secrets in code)
"""
from __future__ import annotations

import os
import mlflow
from databricks.sdk import WorkspaceClient

# Auto-trace every LLM call into MLflow. In a Databricks App this lands in the workspace
# experiment; pair with "MLflow Traces in Unity Catalog" for governed, SQL-queryable traces.
# Best-effort: the OpenAI autolog integration isn't always present (e.g. mlflow-skinny),
# so don't let a missing integration stop the app booting — the @mlflow.trace below still works.
try:
    mlflow.openai.autolog()
except Exception as e:  # noqa: BLE001
    print(f"[agent] mlflow openai autolog unavailable, continuing with manual tracing: {e}")

_w = WorkspaceClient()
# get_open_ai_client() returns an OpenAI client pre-authed against this workspace's
# /serving-endpoints, using the App's service-principal credentials. No token handling.
_client = _w.serving_endpoints.get_open_ai_client()

# The model is configuration, not code. Any chat endpoint works: FM API (always-warm,
# no cold start) or a custom agent endpoint. Default to a small, fast, always-warm model.
LLM_ENDPOINT = os.environ.get("LLM_ENDPOINT", "databricks-claude-haiku-4-5")

SYSTEM_PROMPT = (
    "You are a concise assistant for the reference app. "
    "Answer in 2-3 sentences."
)


@mlflow.trace(name="agent_turn")
def run_turn(user_message: str, history: list[dict] | None = None) -> str:
    """One agent turn. `history` is prior [{role, content}] messages (e.g. from Lakebase)."""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    if history:
        messages.extend(history)
    messages.append({"role": "user", "content": user_message})

    resp = _client.chat.completions.create(
        model=LLM_ENDPOINT,
        messages=messages,
        max_tokens=256,
    )
    return resp.choices[0].message.content
