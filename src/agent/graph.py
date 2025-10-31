"""LangGraph MCP Agent for Claude Code Enhancement.

Provides persistent memory, multi-step planning, and stateful workflow capabilities
to enhance Claude Code through MCP integration.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional

from langgraph.graph import StateGraph, END
from langgraph.runtime import Runtime
from langgraph.store.base import BaseStore
from typing_extensions import TypedDict


class Context(TypedDict, total=False):
    """Context parameters for the agent.

    Set these when creating assistants OR when invoking the graph.
    """

    user_id: str
    session_id: str


@dataclass
class State:
    """State for the MCP-enhanced agent.

    Tracks conversation, memory operations, and planning steps.
    """

    messages: List[Dict[str, Any]] = field(default_factory=list)
    """Conversation history."""

    memory_query: Optional[str] = None
    """Query to search long-term memory."""

    memory_results: List[Dict[str, Any]] = field(default_factory=list)
    """Retrieved memory items."""

    plan_steps: List[str] = field(default_factory=list)
    """Multi-step plan for complex tasks."""

    current_step: int = 0
    """Current step in execution."""

    output: str = ""
    """Final output to return."""


async def retrieve_memory(state: State, runtime: Runtime[Context], *, store: BaseStore) -> Dict[str, Any]:
    """Retrieve relevant memories from the long-term store.

    Uses semantic search to find related past interactions.
    """
    if not state.memory_query:
        return {"memory_results": []}

    context = runtime.context or {}
    namespace = (context.get("user_id", "default"), context.get("session_id", "default"))

    # Search the store for relevant memories
    results = await store.asearch(
        namespace,
        query=state.memory_query,
        limit=5
    )

    memory_results = [
        {
            "key": item.key,
            "value": item.value,
            "score": getattr(item, "score", None)
        }
        for item in results
    ]

    return {"memory_results": memory_results}


async def store_memory(state: State, runtime: Runtime[Context], *, store: BaseStore) -> Dict[str, Any]:
    """Store important information in long-term memory.

    Extracts key insights from current conversation and persists them.
    """
    if not state.messages:
        return {}

    context = runtime.context or {}
    namespace = (context.get("user_id", "default"), context.get("session_id", "default"))

    # Store the last user message as a memory
    # In production, you'd extract key facts/insights here
    for idx, msg in enumerate(state.messages[-3:]):  # Store last 3 messages
        await store.aput(
            namespace,
            f"msg_{runtime.config.get('run_id', 'unknown')}_{idx}",
            msg
        )

    return {}


async def plan_task(state: State, runtime: Runtime[Context]) -> Dict[str, Any]:
    """Create a multi-step plan for complex tasks.

    Breaks down requests into actionable steps.
    """
    # Simple planning logic - in production, use LLM for planning
    messages = state.messages
    if not messages:
        return {"plan_steps": [], "output": "No task specified"}

    last_message = messages[-1].get("content", "")

    # Basic keyword-based planning (replace with LLM-based planning)
    plan = []
    if "code" in last_message.lower() or "analyze" in last_message.lower():
        plan = [
            "Analyze code structure",
            "Identify patterns and issues",
            "Generate recommendations",
            "Format response"
        ]
    elif "memory" in last_message.lower() or "remember" in last_message.lower():
        plan = [
            "Query existing memories",
            "Extract new information",
            "Store in long-term memory",
            "Confirm storage"
        ]
    else:
        plan = [
            "Process request",
            "Generate response"
        ]

    return {"plan_steps": plan, "current_step": 0}


async def execute_step(state: State, runtime: Runtime[Context]) -> Dict[str, Any]:
    """Execute the current step in the plan."""
    if state.current_step >= len(state.plan_steps):
        return {"output": "Plan execution complete"}

    current_plan_step = state.plan_steps[state.current_step]

    # Simple execution - in production, this would call appropriate tools
    output = f"Executed step {state.current_step + 1}: {current_plan_step}"

    return {
        "current_step": state.current_step + 1,
        "output": state.output + "\n" + output if state.output else output
    }


def should_continue(state: State) -> Literal["execute_step", "finalize"]:
    """Determine if more steps need to be executed."""
    if state.current_step < len(state.plan_steps):
        return "execute_step"
    return "finalize"


async def finalize(state: State, runtime: Runtime[Context]) -> Dict[str, Any]:
    """Finalize the response and prepare output."""
    final_output = state.output or "Task completed successfully"

    # Add memory context if available
    if state.memory_results:
        context = f"\n\nRelevant memories ({len(state.memory_results)} found):\n"
        context += "\n".join([f"- {m.get('value', {}).get('content', str(m))[:100]}"
                              for m in state.memory_results[:3]])
        final_output = context + "\n\n" + final_output

    return {"output": final_output}


# Build the graph
workflow = StateGraph(State, context_schema=Context)

# Add nodes
workflow.add_node("retrieve_memory", retrieve_memory)
workflow.add_node("plan_task", plan_task)
workflow.add_node("execute_step", execute_step)
workflow.add_node("store_memory", store_memory)
workflow.add_node("finalize", finalize)

# Define the flow
workflow.add_edge("__start__", "retrieve_memory")
workflow.add_edge("retrieve_memory", "plan_task")
workflow.add_edge("plan_task", "execute_step")
workflow.add_conditional_edges(
    "execute_step",
    should_continue,
    {
        "execute_step": "execute_step",
        "finalize": "store_memory"
    }
)
workflow.add_edge("store_memory", "finalize")
workflow.add_edge("finalize", END)

# Compile the graph
graph = workflow.compile(name="MCP Enhanced Agent")
