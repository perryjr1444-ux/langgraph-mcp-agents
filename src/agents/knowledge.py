"""Knowledge Builder Agent - Institutional knowledge and decision tracking."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict

from langgraph.graph import StateGraph, END
from langgraph.runtime import Runtime
from langgraph.store.base import BaseStore

from src.agents.shared import AgentContext, AgentState, create_namespace


@dataclass
class KnowledgeState(AgentState):
    """State for knowledge capture and retrieval."""

    knowledge_type: str = "decision"  # decision, pattern, convention, architecture
    topic: str = ""
    context_query: str = ""
    decisions: list[Dict[str, Any]] = field(default_factory=list)
    rationale: list[str] = field(default_factory=list)
    alternatives: list[Dict[str, str]] = field(default_factory=list)
    related_decisions: list[Dict[str, Any]] = field(default_factory=list)


async def retrieve_related_knowledge(
    state: KnowledgeState,
    runtime: Runtime[AgentContext],
    *,
    store: BaseStore
) -> Dict[str, Any]:
    """Retrieve related decisions, patterns, and historical context."""
    context = runtime.context or {}
    namespace = create_namespace({**context, "agent_type": "knowledge"})

    query = state.context_query or state.topic
    results = await store.asearch(namespace, query=query, limit=20)

    # Organize by knowledge type
    decisions = []
    patterns = []
    conventions = []

    for item in results:
        value = item.value
        if not isinstance(value, dict):
            continue

        ktype = value.get("knowledge_type")
        if ktype == "decision":
            decisions.append(value)
        elif ktype == "pattern":
            patterns.append(value)
        elif ktype == "convention":
            conventions.append(value)

    return {
        "memory_results": [
            {"key": item.key, "value": item.value, "score": getattr(item, "score", None)}
            for item in results
        ],
        "related_decisions": decisions,
        "metadata": {
            "related_patterns": len(patterns),
            "related_conventions": len(conventions),
            "total_context": len(results)
        }
    }


async def build_knowledge_context(
    state: KnowledgeState,
    runtime: Runtime[AgentContext]
) -> Dict[str, Any]:
    """Build comprehensive context from institutional knowledge."""

    # Extract historical rationale
    historical_rationale = []
    for decision in state.related_decisions:
        if "rationale" in decision:
            historical_rationale.extend(decision["rationale"])

    # Extract alternatives considered
    historical_alternatives = []
    for decision in state.related_decisions:
        if "alternatives" in decision:
            historical_alternatives.extend(decision["alternatives"])

    output = {
        "knowledge_type": state.knowledge_type,
        "topic": state.topic,
        "historical_context": {
            "similar_decisions": len(state.related_decisions),
            "rationale_count": len(historical_rationale),
            "alternatives_explored": len(historical_alternatives)
        },
        "decisions": state.decisions,
        "rationale": state.rationale + historical_rationale[:5],
        "alternatives": state.alternatives + historical_alternatives[:5],
        "metadata": state.metadata
    }

    return {"output": output}


async def store_knowledge(
    state: KnowledgeState,
    runtime: Runtime[AgentContext],
    *,
    store: BaseStore
) -> Dict[str, Any]:
    """Store knowledge for long-term institutional memory."""
    context = runtime.context or {}
    namespace = create_namespace({**context, "agent_type": "knowledge"})

    run_id = runtime.config.get("run_id", "unknown")

    knowledge_entry = {
        "knowledge_type": state.knowledge_type,
        "topic": state.topic,
        "decisions": state.decisions,
        "rationale": state.rationale,
        "alternatives": state.alternatives,
        "context": state.context_query,
        "timestamp": runtime.config.get("timestamp"),
        "user": context.get("user_id", "unknown")
    }

    await store.aput(
        namespace,
        f"{state.knowledge_type}_{state.topic}_{run_id}",
        knowledge_entry
    )

    return {}


# Build the graph
workflow = StateGraph(KnowledgeState, context_schema=AgentContext)

workflow.add_node("retrieve_context", retrieve_related_knowledge)
workflow.add_node("build_context", build_knowledge_context)
workflow.add_node("store_knowledge", store_knowledge)

workflow.add_edge("__start__", "retrieve_context")
workflow.add_edge("retrieve_context", "build_context")
workflow.add_edge("build_context", "store_knowledge")
workflow.add_edge("store_knowledge", END)

knowledge_graph = workflow.compile(name="Knowledge Builder Agent")
