"""Code Analysis Agent - Persistent code understanding and security analysis."""

from __future__ import annotations

import subprocess
import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Literal

from langgraph.graph import StateGraph, END
from langgraph.runtime import Runtime
from langgraph.store.base import BaseStore

from src.agents.shared import AgentContext, AgentState, create_namespace


@dataclass
class CodeAnalysisState(AgentState):
    """State for code analysis tasks."""

    code_snippet: str = ""
    language: str = "python"
    analysis_type: str = "general"  # general, security, performance, style
    findings: list[Dict[str, Any]] = field(default_factory=list)
    patterns: list[str] = field(default_factory=list)


async def retrieve_code_knowledge(
    state: CodeAnalysisState,
    runtime: Runtime[AgentContext],
    *,
    store: BaseStore
) -> Dict[str, Any]:
    """Retrieve relevant code patterns and past analyses."""
    if not state.memory_query:
        query = f"{state.language} {state.analysis_type} analysis patterns"
    else:
        query = state.memory_query

    context = runtime.context or {}
    namespace = create_namespace({**context, "agent_type": "code_analysis"})

    results = await store.asearch(namespace, query=query, limit=10)

    return {
        "memory_results": [
            {"key": item.key, "value": item.value, "score": getattr(item, "score", None)}
            for item in results
        ]
    }


async def analyze_code(
    state: CodeAnalysisState,
    runtime: Runtime[AgentContext]
) -> Dict[str, Any]:
    """Analyze code based on a dynamic set of rules from a JSON file."""
    findings = []
    patterns = []

    try:
        # Use jq to parse the rules file
        process = subprocess.run(
            ['jq', '.', '/opt/agents/langgraph/src/agents/code_analysis_rules.json'],
            capture_output=True,
            text=True,
            check=True
        )
        rules = json.loads(process.stdout)
    except (subprocess.CalledProcessError, FileNotFoundError, json.JSONDecodeError) as e:
        return {
            "error": f"Failed to load or parse analysis rules: {e}",
            "findings": [],
            "patterns": []
        }

    code = state.code_snippet

    for rule in rules:
        try:
            if re.search(rule['pattern'], code):
                findings.append({
                    "severity": rule['severity'],
                    "type": rule.get('type', 'security'),
                    "message": rule['message'],
                    "line": None  # Line number detection can be added later
                })
                patterns.append(rule['name'])
        except re.error as e:
            # Handle invalid regex patterns in the rules file
            print(f"Skipping invalid regex pattern for rule '{rule['name']}': {e}")


    output = {
        "analysis_type": state.analysis_type,
        "language": state.language,
        "findings": findings,
        "patterns_detected": patterns,
        "recommendations": len(findings)
    }

    return {
        "findings": findings,
        "patterns": patterns,
        "output": output
    }


async def store_analysis(
    state: CodeAnalysisState,
    runtime: Runtime[AgentContext],
    *,
    store: BaseStore
) -> Dict[str, Any]:
    """Store analysis results and discovered patterns in memory."""
    context = runtime.context or {}
    namespace = create_namespace({**context, "agent_type": "code_analysis"})

    run_id = runtime.config.get("run_id", "unknown")

    # Store findings
    if state.findings:
        await store.aput(
            namespace,
            f"analysis_{run_id}",
            {
                "type": "analysis",
                "language": state.language,
                "analysis_type": state.analysis_type,
                "findings": state.findings,
                "timestamp": runtime.config.get("timestamp")
            }
        )

    # Store discovered patterns
    for idx, pattern in enumerate(state.patterns):
        await store.aput(
            namespace,
            f"pattern_{run_id}_{idx}",
            {
                "type": "pattern",
                "pattern": pattern,
                "language": state.language,
                "context": state.analysis_type
            }
        )

    return {}


# Build the graph
workflow = StateGraph(CodeAnalysisState, context_schema=AgentContext)

workflow.add_node("retrieve_knowledge", retrieve_code_knowledge)
workflow.add_node("analyze", analyze_code)
workflow.add_node("store_results", store_analysis)

workflow.add_edge("__start__", "retrieve_knowledge")
workflow.add_edge("retrieve_knowledge", "analyze")
workflow.add_edge("analyze", "store_results")
workflow.add_edge("store_results", END)

code_analysis_graph = workflow.compile(name="Code Analysis Agent")
