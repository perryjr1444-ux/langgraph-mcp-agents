"""Shared state and utilities for all specialized agents."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from typing_extensions import TypedDict


class AgentContext(TypedDict, total=False):
    """Shared context for all agents."""

    user_id: str
    session_id: str
    agent_type: str  # code_analysis, research, workflow, knowledge, redteam


@dataclass
class AgentState:
    """Base state for all specialized agents."""

    messages: List[Dict[str, Any]] = field(default_factory=list)
    """Conversation/task history."""

    memory_query: Optional[str] = None
    """Semantic search query for memories."""

    memory_results: List[Dict[str, Any]] = field(default_factory=list)
    """Retrieved memories from vector store."""

    metadata: Dict[str, Any] = field(default_factory=dict)
    """Agent-specific metadata."""

    output: Dict[str, Any] = field(default_factory=dict)
    """Structured output."""

    error: Optional[str] = None
    """Error message if any."""


def create_namespace(context: AgentContext) -> tuple[str, str, str]:
    """Create hierarchical namespace for memory isolation."""
    user_id = context.get("user_id", "default")
    agent_type = context.get("agent_type", "general")
    session_id = context.get("session_id", "default")
    return (user_id, agent_type, session_id)
