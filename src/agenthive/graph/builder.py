"""Graph assembly (blueprint §8.1 state diagram)."""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph

from agenthive.graph import nodes as n
from agenthive.graph.state import ExecutionState


def _after_simple(next_node: str) -> Any:
    def edge(state: ExecutionState) -> str:
        return "finalize" if state.get("outcome") else next_node

    return edge


def _node(fn: Any) -> Any:
    """LangGraph's add_node overloads don't model async (state, config) callables; the
    runtime contract is exercised by tests/workflow."""
    return fn


def build_graph() -> StateGraph[ExecutionState]:
    g: StateGraph[ExecutionState] = StateGraph(ExecutionState)
    g.add_node("load_context", _node(n.load_context))
    g.add_node("plan", _node(n.plan))
    g.add_node("validate_plan", _node(n.validate))
    g.add_node("route", _node(n.route))
    g.add_node("schedule", _node(n.schedule))
    g.add_node("run_specialist", _node(n.specialist))
    g.add_node("critic", _node(n.critic))
    g.add_node("handle_failure", _node(n.handle_failure))
    g.add_node("report", _node(n.report))
    g.add_node("approval_gate", _node(n.approval_gate))
    g.add_node("finalize", _node(n.finalize))

    g.add_edge(START, "load_context")
    g.add_conditional_edges("load_context", _after_simple("plan"), ["plan", "finalize"])
    g.add_conditional_edges("plan", _after_simple("validate_plan"), ["validate_plan", "finalize"])
    g.add_conditional_edges("validate_plan", n.after_validate, ["plan", "route", "finalize"])
    g.add_conditional_edges("route", _after_simple("schedule"), ["schedule", "finalize"])
    g.add_conditional_edges("schedule", n.after_schedule, ["run_specialist", "report", "finalize"])
    g.add_conditional_edges(
        "run_specialist", n.after_specialist, ["critic", "handle_failure", "finalize"]
    )
    g.add_conditional_edges(
        "critic", n.after_critic, ["schedule", "run_specialist", "handle_failure", "finalize"]
    )
    g.add_conditional_edges("handle_failure", _after_simple("schedule"), ["schedule", "finalize"])
    g.add_conditional_edges("report", n.after_report, ["report", "approval_gate", "finalize"])
    g.add_edge("approval_gate", "finalize")
    g.add_edge("finalize", END)
    return g
