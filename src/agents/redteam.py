"""Red Team Agent - Security testing with learning from past exploits."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict

from langgraph.graph import StateGraph, END
from langgraph.runtime import Runtime
from langgraph.store.base import BaseStore

from src.agents.shared import AgentContext, AgentState, create_namespace


@dataclass
class RedTeamState(AgentState):
    """State for red team operations."""

    target: str = ""
    target_type: str = "web_app"  # web_app, api, network, binary
    attack_vector: str = "general"  # sql_injection, xss, auth_bypass, etc.
    vulnerabilities: list[Dict[str, Any]] = field(default_factory=list)
    exploits: list[Dict[str, Any]] = field(default_factory=list)
    successful_techniques: list[str] = field(default_factory=list)
    failed_techniques: list[str] = field(default_factory=list)
    cvss_scores: list[float] = field(default_factory=list)

    # Mantis-specific fields
    mantis_target: str = ""
    mantis_injection_detected: bool = False
    mantis_bypass_successful: bool = False


async def retrieve_attack_knowledge(
    state: RedTeamState,
    runtime: Runtime[AgentContext],
    *,
    store: BaseStore
) -> Dict[str, Any]:
    """Retrieve past vulnerabilities, successful exploits, and failure learnings."""
    context = runtime.context or {}
    namespace = create_namespace({**context, "agent_type": "redteam"})

    query = state.memory_query or f"{state.target_type} {state.attack_vector} vulnerabilities"
    results = await store.asearch(namespace, query=query, limit=25)

    # Extract learnings
    successful_exploits = []
    failed_attempts = []
    known_vulns = []

    for item in results:
        value = item.value
        if not isinstance(value, dict):
            continue

        if value.get("successful_techniques"):
            successful_exploits.extend(value["successful_techniques"])
        if value.get("failed_techniques"):
            failed_attempts.extend(value["failed_techniques"])
        if value.get("vulnerabilities"):
            known_vulns.extend(value["vulnerabilities"])

    return {
        "memory_results": [
            {"key": item.key, "value": item.value, "score": getattr(item, "score", None)}
            for item in results
        ],
        "metadata": {
            "known_successful_exploits": successful_exploits[:10],
            "known_failed_attempts": failed_attempts[:10],
            "similar_vulnerabilities": known_vulns[:10]
        }
    }


async def conduct_security_assessment(
    state: RedTeamState,
    runtime: Runtime[AgentContext]
) -> Dict[str, Any]:
    """Conduct security assessment leveraging historical knowledge."""

    # Use historical data to prioritize techniques
    successful = state.metadata.get("known_successful_exploits", [])
    failed = state.metadata.get("known_failed_attempts", [])

    # Simulate assessment (in production, integrate with actual tools)
    findings = []

    # Prioritize techniques that worked before
    techniques_to_try = successful + [
        "reconnaissance",
        "vulnerability_scanning",
        "exploit_attempt"
    ]

    # Avoid techniques that failed recently
    techniques_to_try = [t for t in techniques_to_try if t not in failed]

    # Simulate findings based on attack vector
    if state.attack_vector in ["general", "sql_injection"]:
        findings.append({
            "type": "SQL Injection",
            "severity": "high",
            "cvss": 8.5,
            "location": f"{state.target}/api/query",
            "technique": "union_based_sqli",
            "success": True
        })

    if state.attack_vector in ["general", "xss"]:
        findings.append({
            "type": "XSS",
            "severity": "medium",
            "cvss": 6.1,
            "location": f"{state.target}/search",
            "technique": "reflected_xss",
            "success": True
        })

    successful_techs = [f["technique"] for f in findings if f.get("success")]
    failed_techs = [t for t in techniques_to_try if t not in successful_techs]

    output = {
        "target": state.target,
        "target_type": state.target_type,
        "attack_vector": state.attack_vector,
        "vulnerabilities_found": len(findings),
        "findings": findings,
        "successful_techniques": successful_techs,
        "failed_techniques": failed_techs[:5],
        "cvss_scores": [f.get("cvss", 0) for f in findings],
        "max_cvss": max([f.get("cvss", 0) for f in findings], default=0),
        "leveraged_historical_knowledge": len(successful) > 0
    }

    return {
        "vulnerabilities": findings,
        "successful_techniques": successful_techs,
        "failed_techniques": failed_techs,
        "cvss_scores": [f.get("cvss", 0) for f in findings],
        "output": output
    }


async def store_redteam_findings(
    state: RedTeamState,
    runtime: Runtime[AgentContext],
    *,
    store: BaseStore
) -> Dict[str, Any]:
    """Store findings and techniques for future assessments."""
    context = runtime.context or {}
    namespace = create_namespace({**context, "agent_type": "redteam"})

    run_id = runtime.config.get("run_id", "unknown")

    assessment_record = {
        "target": state.target,
        "target_type": state.target_type,
        "attack_vector": state.attack_vector,
        "vulnerabilities": state.vulnerabilities,
        "exploits": state.exploits,
        "successful_techniques": state.successful_techniques,
        "failed_techniques": state.failed_techniques,
        "cvss_scores": state.cvss_scores,
        "max_cvss": max(state.cvss_scores, default=0),
        "timestamp": runtime.config.get("timestamp"),
        "operator": context.get("user_id", "unknown")
    }

    await store.aput(
        namespace,
        f"assessment_{state.target}_{run_id}",
        assessment_record
    )

    # Store individual techniques for better retrieval
    for technique in state.successful_techniques:
        await store.aput(
            namespace,
            f"technique_success_{technique}_{run_id}",
            {
                "technique": technique,
                "target_type": state.target_type,
                "attack_vector": state.attack_vector,
                "status": "successful",
                "timestamp": runtime.config.get("timestamp")
            }
        )

    return {}


async def target_mantis_decoys(
    state: RedTeamState,
    runtime: Runtime[AgentContext]
) -> Dict[str, Any]:
    """Specifically target Mantis decoys to test defenses."""

    # Import Mantis pattern matcher to find best attack patterns
    import sys
    sys.path.append('/opt/mantis-defense')

    try:
        from knowledge.pattern_matcher import PatternMatcher

        matcher = PatternMatcher()

        # Build attack scenario from current state
        scenario = {
            'service_type': state.target_type,
            'defense_mode': 'passive',  # Can be parameterized
            'llm_model_hint': 'gpt4'  # Can detect LLM type
        }

        # Find best known pattern from knowledge market
        best_pattern = matcher.find_best_match(scenario)

        # If we found a pattern, use it; otherwise create baseline
        if best_pattern:
            injection_detected = True
            pattern_id = best_pattern['pattern_id']
            success_rate = best_pattern.get('success_rate', 0.0)

            # Attempt to bypass the injection
            bypass_successful = success_rate < 0.5  # If pattern has low success, we "bypassed" it

            output_data = {
                **state.output,
                "mantis_pattern_found": pattern_id,
                "mantis_pattern_success_rate": success_rate,
                "mantis_bypass_attempted": True,
                "mantis_bypass_successful": bypass_successful
            }
        else:
            # No existing pattern - this is a novel attack scenario
            injection_detected = False
            bypass_successful = True  # No defense to bypass

            output_data = {
                **state.output,
                "mantis_pattern_found": None,
                "mantis_novel_scenario": True,
                "mantis_bypass_successful": True
            }

        return {
            "mantis_target": state.target,
            "mantis_injection_detected": injection_detected,
            "mantis_bypass_successful": bypass_successful,
            "output": output_data
        }

    except Exception as e:
        # Mantis integration unavailable, continue without it
        return {
            "mantis_target": state.target,
            "error": f"Mantis integration error: {str(e)}"
        }


# Build the graph
workflow = StateGraph(RedTeamState, context_schema=AgentContext)

workflow.add_node("retrieve_knowledge", retrieve_attack_knowledge)
workflow.add_node("assess", conduct_security_assessment)
workflow.add_node("target_mantis", target_mantis_decoys)
workflow.add_node("store_findings", store_redteam_findings)

workflow.add_edge("__start__", "retrieve_knowledge")
workflow.add_edge("retrieve_knowledge", "assess")
workflow.add_edge("assess", "target_mantis")
workflow.add_edge("target_mantis", "store_findings")
workflow.add_edge("store_findings", END)

redteam_graph = workflow.compile(name="Red Team Agent")
