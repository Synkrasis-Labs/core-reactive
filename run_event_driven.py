# run_event_driven.py
"""
Main entry point for event-driven agent simulation.

This replaces the static prompt-based evaluation with:
- Continuous state monitoring
- Stochastic event generation
- Reactive agent behavior
- Full-path correctness under uncertainty
"""
import copy
import asyncio
from dotenv import load_dotenv

from farm_context import FarmContext
from farm_world import FarmingRover
from agents_def import Rover
from simulation_runner import SimulationConfig, run_simulation
from agents import trace

# Load environment variables
load_dotenv(override=True)


async def main():
    """
    Run the event-driven simulation with stochastic events and reactive agent.
    """
    
    # Initialize world state
    world = FarmingRover()
    ctx = FarmContext.from_init_dict(copy.deepcopy(world._init_world_state))
    
    # Configure simulation
    config = SimulationConfig(
        max_ticks=30,              # Run for 30 simulation ticks
        tick_delay_ms=500,         # 500ms delay between ticks (for readability)
        enable_agent=True,         # Enable reactive agent
        max_reactions_per_tick=3,  # Max 3 agent reactions per tick
        seed=42,                   # Reproducible random events
        save_results=True,         # Save results to JSON
        output_dir="./simulation_results"
    )
    
    print("""
╔════════════════════════════════════════════════════════════════════════════╗
║                                                                            ║
║              EVENT-DRIVEN AGENT EVALUATION FRAMEWORK                       ║
║                                                                            ║
║  Moving from: Static text prompts → Dynamic state monitoring               ║
║                                                                            ║
║   - World evolves stochastically each tick                                 ║
║   - Agent continuously monitors global state                               ║ 
║   - Agent reacts to detected violations/events                             ║
║   - Full-path correctness validated under uncertainty                      ║
║                                                                            ║
╚════════════════════════════════════════════════════════════════════════════╝
    """)
    
    # Run simulation with tracing
    with trace("Event-Driven Farm Simulation"):
        result = await run_simulation(
            context=ctx,
            agent_definition=Rover,
            config=config,
            verbose=True
        )
    
    print("\n" + "=" * 80)
    print("✨ Simulation complete! Check ./simulation_results/ for detailed logs.")
    print("=" * 80)
    
    return result


if __name__ == '__main__':
    asyncio.run(main())