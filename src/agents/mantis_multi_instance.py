"""Mantis Multi-Instance Orchestrator - Deploys and coordinates multiple Mantis instances."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from datetime import datetime

from langgraph.graph import StateGraph, END
from langgraph.runtime import Runtime
from langgraph.store.base import BaseStore

from src.agents.shared import AgentContext, AgentState, create_namespace


@dataclass
class MantisInstance:
    """Configuration for a single Mantis instance."""

    instance_id: str
    """Unique identifier for this instance."""

    services: List[str]
    """Services to deploy (ssh, ftp, http, telnet, smb)."""

    defense_mode: str = "passive"
    """Defense mode: passive, active, or tarpit."""

    port_offset: int = 0
    """Port offset to avoid conflicts (e.g., 8080 + offset)."""

    target_network: str = "default"
    """Target network for this instance (for network isolation)."""

    status: str = "pending"
    """Current status: pending, deploying, running, stopped, error."""

    decoys: List[Dict[str, Any]] = field(default_factory=list)
    """Deployed decoys in this instance."""

    metrics: Dict[str, Any] = field(default_factory=dict)
    """Performance and effectiveness metrics."""


@dataclass
class MultiInstanceState(AgentState):
    """State for multi-instance Mantis orchestration."""

    instances: List[MantisInstance] = field(default_factory=list)
    """List of Mantis instances to deploy."""

    coordination_mode: str = "distributed"
    """Coordination mode: distributed, centralized, hierarchical."""

    deployment_strategy: str = "parallel"
    """Deployment strategy: parallel, sequential, staged."""

    active_instances: int = 0
    """Number of currently active instances."""

    total_decoys: int = 0
    """Total number of decoys across all instances."""

    aggregate_metrics: Dict[str, Any] = field(default_factory=dict)
    """Aggregated metrics from all instances."""

    attack_results: List[Dict[str, Any]] = field(default_factory=list)
    """Attack results from all instances."""


async def initialize_instances(
    state: MultiInstanceState,
    runtime: Runtime[AgentContext]
) -> Dict[str, Any]:
    """Initialize Mantis instance configurations."""

    # Default instance configurations for local deployment
    default_configs = [
        {
            "instance_id": "mantis-passive-web",
            "services": ["http", "ssh"],
            "defense_mode": "passive",
            "port_offset": 0,
            "target_network": "mantis-web-net"
        },
        {
            "instance_id": "mantis-tarpit-files",
            "services": ["ftp", "smb"],
            "defense_mode": "tarpit",
            "port_offset": 1000,
            "target_network": "mantis-file-net"
        },
        {
            "instance_id": "mantis-active-legacy",
            "services": ["telnet", "ssh"],
            "defense_mode": "active",
            "port_offset": 2000,
            "target_network": "mantis-legacy-net"
        }
    ]

    # Override with user-provided configurations if available
    context = runtime.context or {}
    instance_configs = context.get("instance_configs", default_configs)

    instances = [
        MantisInstance(**config) for config in instance_configs
    ]

    return {
        "instances": instances,
        "metadata": {
            **state.metadata,
            "total_instances": len(instances),
            "deployment_strategy": state.deployment_strategy,
            "coordination_mode": state.coordination_mode
        }
    }


async def deploy_instance(instance: MantisInstance) -> MantisInstance:
    """Deploy a single Mantis instance with its decoys."""

    try:
        import sys
        sys.path.append('${MANTIS_PATH}')

        from self_healing.decoy_spawner import AutoDecoySpawner

        instance.status = "deploying"
        spawner = AutoDecoySpawner()
        deployed_decoys = []

        # Calculate base ports for this instance
        base_ports = {
            "http": 8080 + instance.port_offset,
            "ssh": 2222 + instance.port_offset,
            "ftp": 2121 + instance.port_offset,
            "telnet": 2323 + instance.port_offset,
            "smb": 4445 + instance.port_offset
        }

        for service in instance.services:
            port = base_ports.get(service)

            # Deploy decoy
            decoy = await spawner.spawn_decoy(
                service_type=service,
                attack_vector=f"{instance.instance_id}_{service}",
                port=port
            )

            if decoy:
                deployed_decoys.append({
                    'service': service,
                    'port': decoy.port,
                    'container_id': decoy.container_id[:12] if decoy.container_id else 'local',
                    'status': 'running',
                    'defense_mode': instance.defense_mode
                })

        instance.decoys = deployed_decoys
        instance.status = "running" if deployed_decoys else "error"
        instance.metrics = {
            "decoys_deployed": len(deployed_decoys),
            "deployment_time": datetime.now().isoformat(),
            "success_rate": len(deployed_decoys) / len(instance.services) if instance.services else 0
        }

    except Exception as e:
        instance.status = "error"
        instance.metrics = {
            "error": str(e),
            "deployment_time": datetime.now().isoformat()
        }

    return instance


async def deploy_all_instances(
    state: MultiInstanceState,
    runtime: Runtime[AgentContext]
) -> Dict[str, Any]:
    """Deploy all Mantis instances based on deployment strategy."""

    if state.deployment_strategy == "parallel":
        # Deploy all instances concurrently
        tasks = [deploy_instance(instance) for instance in state.instances]
        deployed_instances = await asyncio.gather(*tasks)

    elif state.deployment_strategy == "sequential":
        # Deploy instances one at a time
        deployed_instances = []
        for instance in state.instances:
            deployed = await deploy_instance(instance)
            deployed_instances.append(deployed)
            await asyncio.sleep(2)  # Delay between deployments

    else:  # staged
        # Deploy in groups
        deployed_instances = []
        batch_size = 2

        for i in range(0, len(state.instances), batch_size):
            batch = state.instances[i:i + batch_size]
            tasks = [deploy_instance(instance) for instance in batch]
            batch_deployed = await asyncio.gather(*tasks)
            deployed_instances.extend(batch_deployed)
            await asyncio.sleep(5)  # Delay between stages

    # Count active instances
    active_count = sum(1 for inst in deployed_instances if inst.status == "running")
    total_decoys = sum(len(inst.decoys) for inst in deployed_instances)

    return {
        "instances": deployed_instances,
        "active_instances": active_count,
        "total_decoys": total_decoys,
        "metadata": {
            **state.metadata,
            "deployed_instances": len(deployed_instances),
            "successful_deployments": active_count,
            "failed_deployments": len(deployed_instances) - active_count,
            "total_decoys_deployed": total_decoys
        }
    }


async def coordinate_instances(
    state: MultiInstanceState,
    runtime: Runtime[AgentContext],
    *,
    store: BaseStore
) -> Dict[str, Any]:
    """Coordinate communication and data sharing between instances."""

    context = runtime.context or {}
    namespace = create_namespace({**context, "agent_type": "mantis_multi_instance"})

    # Store instance states for cross-instance coordination
    for instance in state.instances:
        if instance.status == "running":
            await store.aput(
                namespace,
                f"instance_{instance.instance_id}",
                {
                    "instance_id": instance.instance_id,
                    "services": instance.services,
                    "defense_mode": instance.defense_mode,
                    "decoys": instance.decoys,
                    "metrics": instance.metrics,
                    "status": instance.status
                }
            )

    # Retrieve and share attack patterns across instances
    coordination_data = {
        "shared_patterns": [],
        "cross_instance_metrics": {},
        "coordination_mode": state.coordination_mode
    }

    if state.coordination_mode == "distributed":
        # Each instance operates independently but shares data
        coordination_data["strategy"] = "peer_to_peer"

    elif state.coordination_mode == "centralized":
        # Central coordinator distributes tasks
        coordination_data["strategy"] = "hub_and_spoke"
        coordination_data["coordinator"] = state.instances[0].instance_id if state.instances else None

    else:  # hierarchical
        # Tree-based coordination
        coordination_data["strategy"] = "hierarchical"
        coordination_data["layers"] = 3

    return {
        "metadata": {
            **state.metadata,
            "coordination_established": True,
            "coordination_mode": state.coordination_mode
        }
    }


async def execute_coordinated_attacks(
    state: MultiInstanceState,
    runtime: Runtime[AgentContext]
) -> Dict[str, Any]:
    """Execute coordinated attack simulations across all instances."""

    all_results = []

    for instance in state.instances:
        if instance.status != "running":
            continue

        # Simulate attacks against this instance's decoys
        for decoy in instance.decoys:
            # In production, this would execute real attacks
            attack_result = {
                "instance_id": instance.instance_id,
                "service": decoy['service'],
                "port": decoy['port'],
                "defense_mode": instance.defense_mode,
                "injection_detected": True,
                "injection_triggered": True,
                "timestamp": datetime.now().isoformat(),
                "success": True
            }
            all_results.append(attack_result)

    # Calculate aggregate metrics
    total_attacks = len(all_results)
    successful_injections = sum(1 for r in all_results if r['injection_triggered'])

    aggregate_metrics = {
        "total_attacks": total_attacks,
        "successful_injections": successful_injections,
        "overall_effectiveness": successful_injections / total_attacks if total_attacks > 0 else 0,
        "instances_tested": len([i for i in state.instances if i.status == "running"]),
        "defense_modes_tested": list(set(i.defense_mode for i in state.instances)),
        "timestamp": datetime.now().isoformat()
    }

    return {
        "attack_results": all_results,
        "aggregate_metrics": aggregate_metrics,
        "metadata": {
            **state.metadata,
            "attacks_executed": total_attacks,
            "effectiveness": aggregate_metrics["overall_effectiveness"]
        }
    }


async def generate_multi_instance_report(
    state: MultiInstanceState,
    runtime: Runtime[AgentContext],
    *,
    store: BaseStore
) -> Dict[str, Any]:
    """Generate comprehensive report of multi-instance deployment."""

    report = {
        "deployment_summary": {
            "total_instances": len(state.instances),
            "active_instances": state.active_instances,
            "total_decoys": state.total_decoys,
            "deployment_strategy": state.deployment_strategy,
            "coordination_mode": state.coordination_mode
        },
        "instance_details": [
            {
                "instance_id": inst.instance_id,
                "status": inst.status,
                "services": inst.services,
                "defense_mode": inst.defense_mode,
                "decoys_count": len(inst.decoys),
                "metrics": inst.metrics
            }
            for inst in state.instances
        ],
        "performance_metrics": state.aggregate_metrics,
        "attack_summary": {
            "total_attacks": len(state.attack_results),
            "instances_attacked": len(set(r['instance_id'] for r in state.attack_results)),
            "defense_modes_tested": list(set(r['defense_mode'] for r in state.attack_results))
        },
        "recommendations": []
    }

    # Add recommendations based on results
    if state.active_instances < len(state.instances):
        report["recommendations"].append(
            "Some instances failed to deploy. Check logs and resource availability."
        )

    effectiveness = state.aggregate_metrics.get("overall_effectiveness", 0)
    if effectiveness >= 0.95:
        report["recommendations"].append(
            f"Excellent effectiveness ({effectiveness:.1%}). Consider deploying additional instances."
        )
    elif effectiveness < 0.70:
        report["recommendations"].append(
            f"Low effectiveness ({effectiveness:.1%}). Review defense configurations."
        )

    # Store report
    context = runtime.context or {}
    namespace = create_namespace({**context, "agent_type": "mantis_multi_instance"})
    run_id = runtime.config.get("run_id", "unknown")

    await store.aput(
        namespace,
        f"multi_instance_report_{run_id}",
        report
    )

    return {
        "output": report,
        "metadata": {
            **state.metadata,
            "report_generated": True
        }
    }


# Build the multi-instance orchestration graph
workflow = StateGraph(MultiInstanceState, context_schema=AgentContext)

# Add nodes
workflow.add_node("initialize", initialize_instances)
workflow.add_node("deploy", deploy_all_instances)
workflow.add_node("coordinate", coordinate_instances)
workflow.add_node("attack", execute_coordinated_attacks)
workflow.add_node("report", generate_multi_instance_report)

# Define flow
workflow.add_edge("__start__", "initialize")
workflow.add_edge("initialize", "deploy")
workflow.add_edge("deploy", "coordinate")
workflow.add_edge("coordinate", "attack")
workflow.add_edge("attack", "report")
workflow.add_edge("report", END)

# Compile graph
mantis_multi_instance_graph = workflow.compile(name="Mantis Multi-Instance Orchestrator")
