"""Research Agent - Multi-session knowledge accumulation and synthesis."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict

from langgraph.graph import StateGraph, END
from langgraph.runtime import Runtime
from langgraph.store.base import BaseStore

from src.agents.shared import AgentContext, AgentState, create_namespace


@dataclass
class ResearchState(AgentState):
    """State for research tasks."""

    topic: str = ""
    research_type: str = "general"  # general, technology, comparison, deep_dive
    sources: list[Dict[str, str]] = field(default_factory=list)
    insights: list[str] = field(default_factory=list)
    related_topics: list[str] = field(default_factory=list)


async def retrieve_prior_research(
    state: ResearchState,
    runtime: Runtime[AgentContext],
    *,
    store: BaseStore
) -> Dict[str, Any]:
    """Retrieve related research from past sessions."""
    context = runtime.context or {}
    namespace = create_namespace({**context, "agent_type": "research"})

    query = state.memory_query or state.topic
    results = await store.asearch(namespace, query=query, limit=15)

    # Extract related topics from past research
    related = set()
    for item in results:
        value = item.value
        if isinstance(value, dict):
            related.update(value.get("related_topics", []))
            if "topic" in value and value["topic"] != state.topic:
                related.add(value["topic"])

    return {
        "memory_results": [
            {"key": item.key, "value": item.value, "score": getattr(item, "score", None)}
            for item in results
        ],
        "related_topics": list(related)[:5]
    }


async def synthesize_research(
    state: ResearchState,
    runtime: Runtime[AgentContext]
) -> Dict[str, Any]:
    """Synthesize current and historical research."""

    # Combine historical insights
    historical_insights = []
    for mem in state.memory_results:
        value = mem.get("value", {})
        if isinstance(value, dict) and "insights" in value:
            historical_insights.extend(value["insights"])

    # Current research insights (in production, fetch from web/docs)
    current_insights = [
        f"Researching: {state.topic}",
        f"Type: {state.research_type}",
        f"Found {len(state.memory_results)} related past research items"
    ]

    all_insights = historical_insights + current_insights

    output = {
        "topic": state.topic,
        "research_type": state.research_type,
        "total_insights": len(all_insights),
        "historical_context": len(historical_insights),
        "new_findings": len(current_insights),
        "related_topics": state.related_topics,
        "insights": all_insights[:10]  # Top 10
    }

    return {
        "insights": all_insights,
        "output": output
    }


async def store_research(
    state: ResearchState,
    runtime: Runtime[AgentContext],
    *,
    store: BaseStore
) -> Dict[str, Any]:
    """Store research findings for future sessions."""
    context = runtime.context or {}
    namespace = create_namespace({**context, "agent_type": "research"})

    run_id = runtime.config.get("run_id", "unknown")

    await store.aput(
        namespace,
        f"research_{run_id}",
        {
            "type": "research",
            "topic": state.topic,
            "research_type": state.research_type,
            "insights": state.insights,
            "sources": state.sources,
            "related_topics": state.related_topics,
            "timestamp": runtime.config.get("timestamp")
        }
    )

    return {}


# Build the graph
workflow = StateGraph(ResearchState, context_schema=AgentContext)

workflow.add_node("retrieve_prior", retrieve_prior_research)
workflow.add_node("synthesize", synthesize_research)
workflow.add_node("store_findings", store_research)

workflow.add_edge("__start__", "retrieve_prior")
workflow.add_edge("retrieve_prior", "synthesize")
workflow.add_edge("synthesize", "store_findings")
workflow.add_edge("store_findings", END)

research_graph = workflow.compile(name="Research Agent")
