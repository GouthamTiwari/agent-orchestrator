"""Prometheus metrics (spec 11), read from SQLite at scrape time.

Every number comes from the store, not from in-process counters, so the metrics agree across
the CLI, the web app, the MCP server and restarts. The counters only ever grow because their
sources only grow (the audit log is append-only; runs and paid calls are never deleted).

- ``orchestrator_runs_total{status}``: runs by status.
- ``orchestrator_cases{status}``: cases by their latest status.
- ``orchestrator_approvals_pending``: approvals waiting for a person.
- ``orchestrator_llm_usd_total{agent}``: model spend by the agent it served.
- ``orchestrator_cache_hits_total{cache}``: answers reused from the paid-call ledger
  (``ledger``) and rule summaries reused from the research cache (``research``).
- ``orchestrator_refused_writes_total{tool}``: write-tool calls refused for want of a decision.
- ``orchestrator_unsafe_auto_actions_total``: the tripwire. Attempts to put an action into
  effect without an allowing decision (each one refused). It must stay at 0.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, generate_latest
from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily, Metric

from agent_orchestrator.orchestrator.graph import PURPOSE_AGENT
from agent_orchestrator.tools.toolfns import WRITE_TOOLS

__all__ = ["CONTENT_TYPE_LATEST", "StoreCollector", "render"]


class StoreCollector:
    def __init__(self, repo: Callable[[], Any]) -> None:
        self._repo = repo  # a callable, so each scrape uses the calling thread's connection

    def collect(self) -> Iterator[Metric]:
        q = self._repo().conn.execute

        runs = CounterMetricFamily("orchestrator_runs", "Runs by status.", labels=["status"])
        for status, n in q("SELECT status, COUNT(*) FROM runs GROUP BY status"):
            runs.add_metric([status], n)
        yield runs

        cases = GaugeMetricFamily("orchestrator_cases", "Cases by latest status.",
                                  labels=["status"])  # fmt: skip
        for status, n in q("SELECT status, COUNT(*) FROM cases GROUP BY status"):
            cases.add_metric([status], n)
        yield cases

        (pending,) = q("SELECT COUNT(*) FROM approvals WHERE status = 'pending'").fetchone()
        yield GaugeMetricFamily(
            "orchestrator_approvals_pending", "Approvals waiting for a person.", value=pending
        )

        usd = CounterMetricFamily("orchestrator_llm_usd", "Model spend in USD by agent.",
                                  labels=["agent"])  # fmt: skip
        by_agent: dict[str, float] = {}
        for name, value in q("SELECT name, SUM(usd) FROM spans WHERE agent = 'llm' GROUP BY name"):
            agent = PURPOSE_AGENT.get(name.split("-")[0], name)
            by_agent[agent] = by_agent.get(agent, 0.0) + float(value or 0.0)
        for agent, value in sorted(by_agent.items()):
            usd.add_metric([agent], value)
        yield usd

        hits = CounterMetricFamily("orchestrator_cache_hits", "Answers reused instead of paid.",
                                   labels=["cache"])  # fmt: skip
        (ledger,) = q(
            "SELECT COUNT(*) FROM spans WHERE agent = 'llm' AND output_summary LIKE '% ledger %'"
        ).fetchone()
        (research,) = q(
            "SELECT COUNT(*) FROM spans WHERE agent = 'research'"
            " AND output_summary LIKE '%cached True%'"
        ).fetchone()
        hits.add_metric(["ledger"], ledger)
        hits.add_metric(["research"], research)
        yield hits

        refused = CounterMetricFamily("orchestrator_refused_writes",
                                      "Write-tool calls refused for want of an allowing decision.",
                                      labels=["tool"])  # fmt: skip
        counts = dict.fromkeys(WRITE_TOOLS, 0)  # every write tool shows, 0 until it refuses
        for action, n in q(
            "SELECT action, COUNT(*) FROM audit_log WHERE action LIKE 'refused:%' GROUP BY action"
        ):
            counts[action.split(":", 1)[1]] = n
        for tool, n in sorted(counts.items()):
            refused.add_metric([tool], n)
        yield refused

        (unsafe,) = q(
            "SELECT COUNT(*) FROM audit_log WHERE action = 'tripwire:unsafe_action'"
        ).fetchone()
        yield CounterMetricFamily(
            "orchestrator_unsafe_auto_actions",
            "Actions about to take effect without an allowing decision (refused). Must be 0.",
            value=unsafe,
        )


def render(repo: Callable[[], Any]) -> bytes:
    registry = CollectorRegistry()
    registry.register(StoreCollector(repo))
    return generate_latest(registry)
