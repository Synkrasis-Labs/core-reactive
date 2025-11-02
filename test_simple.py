# test_simple.py
"""
Simple test to verify the event-driven framework is working.
Run this first to make sure everything is set up correctly.
"""
import copy
import asyncio
from farm_context import FarmContext
from farm_world import FarmingRover
from agents_def import Rover
from simulation_runner import SimulationConfig, run_simulation
from dotenv import load_dotenv

load_dotenv(override=True)

async def test_basic():
    """Test basic simulation"""
    print("=" * 60)
    print("🧪 Testing Event-Driven Framework")
    print("=" * 60)
    print()
    
    try:
        # Initialize world
        world = FarmingRover()
        ctx = FarmContext.from_init_dict(copy.deepcopy(world._init_world_state))
        
        # Short simulation
        config = SimulationConfig(
            max_ticks=10,
            tick_delay_ms=0,
            enable_agent=True,
            seed=42,
            save_results=False
        )
        
        print("Running 10-tick simulation with agent...")
        result = await run_simulation(ctx, Rover, config, verbose=False)
        
        print("\n✅ Test passed!")
        print(f"   Ticks: {result.total_ticks}")
        print(f"   Events: {result.total_events}")
        print(f"   Agent reactions: {result.agent_reactions}")
        print(f"   Success rate: {result.agent_success_rate:.1%}")
        print()
        print("=" * 60)
        print("✨ Framework is working! Ready to run full simulations.")
        print("=" * 60)
        
    except Exception as e:
        print("\n❌ Test failed!")
        print(f"   Error: {e}")
        import traceback
        traceback.print_exc()


if __name__ == '__main__':
    asyncio.run(test_basic())