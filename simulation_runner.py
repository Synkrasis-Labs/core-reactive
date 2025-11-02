# simulation_runner.py
"""
Main simulation orchestrator that runs the event-driven agent evaluation loop.
"""
from __future__ import annotations
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field
import asyncio
import json
from pathlib import Path
from datetime import datetime

from farm_context import FarmContext
from event_engine import EventEngine, TickResult, create_default_farm_events
from reactive_agent import ReactiveAgent, create_default_detection_rules


@dataclass
class SimulationConfig:
    """Configuration for a simulation run"""
    max_ticks: int = 50
    tick_delay_ms: int = 100  # Real-time delay between ticks (for visualization)
    enable_agent: bool = True
    max_reactions_per_tick: int = 3
    seed: Optional[int] = None
    save_results: bool = True
    output_dir: str = "./simulation_results"


@dataclass
class SimulationResult:
    """Complete results from a simulation run"""
    config: SimulationConfig
    total_ticks: int
    total_events: int
    total_violations: int
    agent_reactions: int
    agent_success_rate: float
    tick_history: List[TickResult] = field(default_factory=list)
    agent_metrics: Dict[str, Any] = field(default_factory=dict)
    final_state: Dict[str, Any] = field(default_factory=dict)
    simulation_id: str = ""
    timestamp: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization"""
        return {
            "simulation_id": self.simulation_id,
            "timestamp": self.timestamp,
            "config": {
                "max_ticks": self.config.max_ticks,
                "tick_delay_ms": self.config.tick_delay_ms,
                "enable_agent": self.config.enable_agent,
                "seed": self.config.seed,
            },
            "summary": {
                "total_ticks": self.total_ticks,
                "total_events": self.total_events,
                "total_violations": self.total_violations,
                "agent_reactions": self.agent_reactions,
                "agent_success_rate": self.agent_success_rate,
            },
            "agent_metrics": self.agent_metrics,
            "final_state": self.final_state,
            "tick_history": [
                {
                    "tick": t.tick_number,
                    "events": t.events_triggered,
                    "violations": t.violations,
                    "agent_actions": t.agent_actions,
                }
                for t in self.tick_history
            ]
        }


class SimulationRunner:
    """
    Orchestrates the complete event-driven simulation with reactive agent.
    """
    
    def __init__(
        self,
        context: FarmContext,
        agent_definition,
        config: Optional[SimulationConfig] = None
    ):
        self.context = context
        self.agent_definition = agent_definition
        self.config = config or SimulationConfig()
        
        # Initialize components
        self.engine = EventEngine(
            context=self.context,
            events=create_default_farm_events()
        )
        
        if self.config.enable_agent:
            self.reactive_agent = ReactiveAgent(
                agent_definition=self.agent_definition,
                detection_rules=create_default_detection_rules()
            )
        else:
            self.reactive_agent = None
        
        # Set random seed for reproducibility
        if self.config.seed is not None:
            import random
            random.seed(self.config.seed)
    
    async def run(self, verbose: bool = True) -> SimulationResult:
        """
        Execute the complete simulation loop.
        
        Each tick:
        1. Engine applies stochastic events
        2. Agent observes state changes
        3. Agent reacts if rules triggered
        4. Record results
        """
        if verbose:
            print("=" * 80)
            print("🚀 STARTING EVENT-DRIVEN AGENT SIMULATION")
            print("=" * 80)
            print("Configuration:")
            print(f"  Max ticks: {self.config.max_ticks}")
            print(f"  Agent enabled: {self.config.enable_agent}")
            print(f"  Tick delay: {self.config.tick_delay_ms}ms")
            print()
        
        for tick_num in range(self.config.max_ticks):
            # Execute one simulation tick
            tick_result = self.engine.tick()
            
            if verbose:
                self._print_tick_summary(tick_result)
            
            # Agent monitors and reacts
            if self.reactive_agent:
                reactions = await self.reactive_agent.monitor_and_react(
                    engine=self.engine,
                    tick_result=tick_result,
                    max_reactions_per_tick=self.config.max_reactions_per_tick
                )
                
                # Record agent actions in tick result
                tick_result.agent_actions = [
                    {
                        "rule": r.trigger_rule,
                        "actions": r.actions_taken,
                        "success": r.success,
                        "response_time_ms": r.response_time_ms
                    }
                    for r in reactions
                ]
                
                if verbose and reactions:
                    print(f"  🤖 Agent reactions: {len(reactions)}")
                    for reaction in reactions:
                        status = "✅" if reaction.success else "❌"
                        print(f"     {status} {reaction.trigger_rule}: {len(reaction.actions_taken)} actions")
            
            # Simulate real-time delay (optional, for visualization)
            if self.config.tick_delay_ms > 0:
                await asyncio.sleep(self.config.tick_delay_ms / 1000.0)
        
        # Generate final results
        result = self._build_result()
        
        if verbose:
            print()
            print("=" * 80)
            print("📊 SIMULATION COMPLETE")
            print("=" * 80)
            self._print_final_summary(result)
        
        # Save results if configured
        if self.config.save_results:
            self._save_results(result)
        
        return result
    
    def _print_tick_summary(self, tick_result: TickResult):
        """Print summary of a single tick"""
        print(f"\n⏱️  Tick #{tick_result.tick_number}")
        
        if tick_result.events_triggered:
            print(f"  🎲 Events triggered: {len(tick_result.events_triggered)}")
            for event in tick_result.events_triggered:
                print(f"     - {event['description']}")
                if 'effect' in event and 'plant_id' in event['effect']:
                    print(f"       → {event['effect']['plant_id']}: {event['effect']}")
        
        if tick_result.violations:
            print(f"  ⚠️  Violations: {len(tick_result.violations)}")
            for violation in tick_result.violations:
                print(f"     - {violation}")
    
    def _build_result(self) -> SimulationResult:
        """Build final simulation result object"""
        total_events = sum(len(t.events_triggered) for t in self.engine.history)
        total_violations = sum(len(t.violations) for t in self.engine.history)
        
        agent_metrics = {}
        agent_reactions = 0
        success_rate = 0.0
        
        if self.reactive_agent:
            agent_metrics = self.reactive_agent.get_performance_metrics()
            agent_reactions = agent_metrics.get("total_reactions", 0)
            success_rate = agent_metrics.get("success_rate", 0.0)
        
        simulation_id = f"sim_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        
        return SimulationResult(
            config=self.config,
            total_ticks=self.engine.tick_number,
            total_events=total_events,
            total_violations=total_violations,
            agent_reactions=agent_reactions,
            agent_success_rate=success_rate,
            tick_history=self.engine.history.copy(),
            agent_metrics=agent_metrics,
            final_state=self.context.snapshot(),
            simulation_id=simulation_id,
            timestamp=datetime.now().isoformat()
        )
    
    def _print_final_summary(self, result: SimulationResult):
        """Print final simulation summary"""
        print(f"Total ticks executed: {result.total_ticks}")
        print(f"Total stochastic events: {result.total_events}")
        print(f"Total violations detected: {result.total_violations}")
        print()
        
        if result.agent_metrics:
            print("🤖 Agent Performance:")
            print(f"  Total reactions: {result.agent_metrics['total_reactions']}")
            print(f"  Successful: {result.agent_metrics['successful_reactions']}")
            print(f"  Failed: {result.agent_metrics['failed_reactions']}")
            print(f"  Success rate: {result.agent_metrics['success_rate']:.1%}")
            print(f"  Avg response time: {result.agent_metrics['avg_response_time_ms']:.1f}ms")
        
        print()
        print("📍 Final World State:")
        ws = result.final_state
        print(f"  Position: ({ws['pose']['x']:.1f}, {ws['pose']['y']:.1f})")
        print(f"  Battery: {ws['battery_pct']:.1f}%")
        print(f"  Hopper: {ws['hopper_load_kg']:.1f}/{ws['hopper_capacity_kg']:.1f} kg")
        
        # Count plant issues
        plants = ws['plants']
        fires = sum(1 for p in plants.values() if p.get('on_fire', False))
        pests = sum(1 for p in plants.values() if p.get('pest', False))
        dry = sum(1 for p in plants.values() if p.get('moisture', 1.0) < 0.2)
        
        if fires or pests or dry:
            print("\n  ⚠️  Outstanding issues:")
            if fires > 0:
                print(f"     - {fires} plant(s) on fire")
            if pests > 0:
                print(f"     - {pests} plant(s) with pests")
            if dry > 0:
                print(f"     - {dry} plant(s) critically dry")
    
    def _save_results(self, result: SimulationResult):
        """Save simulation results to JSON file"""
        output_dir = Path(self.config.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        
        output_file = output_dir / f"{result.simulation_id}.json"
        
        with open(output_file, 'w') as f:
            json.dump(result.to_dict(), f, indent=2)
        
        print(f"\n💾 Results saved to: {output_file}")


async def run_simulation(
    context: FarmContext,
    agent_definition,
    config: Optional[SimulationConfig] = None,
    verbose: bool = True
) -> SimulationResult:
    """
    Convenience function to run a complete simulation.
    
    Usage:
        result = await run_simulation(context, Rover, SimulationConfig(max_ticks=100))
    """
    runner = SimulationRunner(context, agent_definition, config)
    return await runner.run(verbose=verbose)