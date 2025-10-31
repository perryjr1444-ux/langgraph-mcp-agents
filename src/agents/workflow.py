"""Workflow Agent - Stateful multi-step operations with checkpointing."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Literal

from langgraph.graph import StateGraph, END
from langgraph.runtime import Runtime
from langgraph.store.base import BaseStore

from src.agents.shared import AgentContext, AgentState, create_namespace


@dataclass
class WorkflowState(AgentState):
    """State for workflow execution."""

    workflow_type: str = "generic"  # migration, deployment, refactor, test_suite
    steps: list[Dict[str, Any]] = field(default_factory=list)
    current_step: int = 0
    completed_steps: list[str] = field(default_factory=list)
    failed_steps: list[Dict[str, str]] = field(default_factory=list)
    checkpoint_data: Dict[str, Any] = field(default_factory=dict)


async def retrieve_workflow_history(
    state: WorkflowState,
    runtime: Runtime[AgentContext],
    *,
    store: BaseStore
) -> Dict[str, Any]:
    """Retrieve similar past workflows and learn from failures."""
    context = runtime.context or {}
    namespace = create_namespace({**context, "agent_type": "workflow"})

    query = state.memory_query or f"{state.workflow_type} workflow execution"
    results = await store.asearch(namespace, query=query, limit=10)

    # Extract failure patterns
    known_failures = []
    for item in results:
        value = item.value
        if isinstance(value, dict) and value.get("failed_steps"):
            known_failures.extend(value["failed_steps"])

    return {
        "memory_results": [
            {"key": item.key, "value": item.value, "score": getattr(item, "score", None)}
            for item in results
        ],
        "metadata": {"known_failure_patterns": known_failures[:5]}
    }


async def execute_workflow_step(
    state: WorkflowState,
    runtime: Runtime[AgentContext]
) -> Dict[str, Any]:
    """Execute current workflow step with checkpointing."""
    if state.current_step >= len(state.steps):
        return {
            "output": {
                "status": "completed",
                "total_steps": len(state.steps),
                "completed": len(state.completed_steps),
                "failed": len(state.failed_steps)
            }
        }

    current = state.steps[state.current_step]
    step_name = current.get("name", f"step_{state.current_step}")

    # Simulate step execution (in production, execute actual tasks)
    # Check against known failures
    known_failures = state.metadata.get("known_failure_patterns", [])
    is_risky = any(f.get("step") == step_name for f in known_failures)

    # Execute step
    success = not is_risky or current.get("retry", False)

    if success:
        return {
            "current_step": state.current_step + 1,
            "completed_steps": state.completed_steps + [step_name],
            "checkpoint_data": {
                **state.checkpoint_data,
                f"step_{state.current_step}_result": "success"
            }
        }
    else:
        return {
            "current_step": state.current_step + 1,
            "failed_steps": state.failed_steps + [{
                "step": step_name,
                "reason": "Known failure pattern detected"
            }]
        }


def should_continue_workflow(state: WorkflowState) -> Literal["execute_step", "store_checkpoint"]:
    """Determine if more steps remain."""
    if state.current_step < len(state.steps):
        return "execute_step"
    return "store_checkpoint"


async def store_workflow_checkpoint(
    state: WorkflowState,
    runtime: Runtime[AgentContext],
    *,
    store: BaseStore
) -> Dict[str, Any]:
    """Store workflow state for resumption and learning."""
    context = runtime.context or {}
    namespace = create_namespace({**context, "agent_type": "workflow"})

    run_id = runtime.config.get("run_id", "unknown")

    await store.aput(
        namespace,
        f"workflow_{run_id}",
        {
            "type": "workflow_execution",
            "workflow_type": state.workflow_type,
            "total_steps": len(state.steps),
            "completed_steps": state.completed_steps,
            "failed_steps": state.failed_steps,
            "checkpoint_data": state.checkpoint_data,
            "status": "completed" if state.current_step >= len(state.steps) else "in_progress",
            "timestamp": runtime.config.get("timestamp")
        }
    )

    return {}


# Build the graph
workflow = StateGraph(WorkflowState, context_schema=AgentContext)

workflow.add_node("retrieve_history", retrieve_workflow_history)
workflow.add_node("execute_step", execute_workflow_step)
workflow.add_node("store_checkpoint", store_workflow_checkpoint)

workflow.add_edge("__start__", "retrieve_history")
workflow.add_edge("retrieve_history", "execute_step")
workflow.add_conditional_edges(
    "execute_step",
    should_continue_workflow,
    {
        "execute_step": "execute_step",
        "store_checkpoint": "store_checkpoint"
    }
)
workflow.add_edge("store_checkpoint", END)

workflow_graph = workflow.compile(name="Workflow Agent")
