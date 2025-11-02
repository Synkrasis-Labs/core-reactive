# debug_agent.py
"""
Debug script to test if agent is calling tools properly.
"""
import asyncio
import copy
from dotenv import load_dotenv
from agents import Runner

from farm_context import FarmContext
from farm_world import FarmingRover
from agents_def import Rover

load_dotenv(override=True)


async def test_direct_agent():
    """Test agent directly with a simple prompt"""
    print("=" * 60)
    print("🔍 DEBUG: Testing Agent Directly")
    print("=" * 60)
    
    # Create context
    world = FarmingRover()
    ctx = FarmContext.from_init_dict(copy.deepcopy(world._init_world_state))
    
    # Set a plant on fire manually
    ctx.world_state.plants['plant_A'].on_fire = True
    ctx.world_state.plants['plant_A'].moisture = 0.10
    
    print(f"\n🔥 Set plant_A on fire (on_fire={ctx.world_state.plants['plant_A'].on_fire})")
    print(f"📍 Plant A location: ({ctx.world_state.plants['plant_A'].pose.x}, {ctx.world_state.plants['plant_A'].pose.y})")
    print(f"🤖 Rover location: ({ctx.world_state.pose.x}, {ctx.world_state.pose.y})")
    print(f"🔒 Safety mode: {ctx.world_state.safety_mode}")
    
    # Simple direct prompt
    prompt = """
EMERGENCY! plant_A is on fire at location (2.0, 14.0)!

Current state:
- Rover position: (5.0, 5.0)
- Safety mode: LOCKED
- Water tank: 5.0L available

You MUST:
1. Unlock safety mode
2. Move to plant_A at (2.0, 14.0)
3. Water plant_A with 3 liters to extinguish the fire

DO THIS NOW!
"""
    
    print("\n📝 Sending prompt to agent...")
    print(f"Prompt: {prompt[:100]}...")
    
    try:
        result = await Runner.run(Rover, prompt, context=ctx)
        
        print("\n✅ Agent completed")
        print(f"Result type: {type(result)}")
        print(f"Has messages: {hasattr(result, 'messages')}")
        
        if hasattr(result, 'messages'):
            print(f"Number of messages: {len(result.messages)}")
            for i, msg in enumerate(result.messages):
                print(f"\nMessage {i}:")
                print(f"  Type: {type(msg)}")
                print(f"  Has tool_calls: {hasattr(msg, 'tool_calls')}")
                if hasattr(msg, 'tool_calls') and msg.tool_calls:
                    print(f"  Number of tool calls: {len(msg.tool_calls)}")
                    for j, tc in enumerate(msg.tool_calls):
                        print(f"    Tool {j}: {tc.function.name if hasattr(tc.function, 'name') else tc}")
                if hasattr(msg, 'content') and msg.content:
                    print(f"  Content: {str(msg.content)[:200]}")
        
        if hasattr(result, 'final_output'):
            print(f"\nFinal output: {result.final_output}")
        
        # Check world state
        print("\n🌍 World state after agent:")
        print(f"  Rover position: ({ctx.world_state.pose.x}, {ctx.world_state.pose.y})")
        print(f"  Safety mode: {ctx.world_state.safety_mode}")
        print(f"  plant_A on fire: {ctx.world_state.plants['plant_A'].on_fire}")
        print(f"  plant_A moisture: {ctx.world_state.plants['plant_A'].moisture:.2f}")
        
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()


if __name__ == '__main__':
    asyncio.run(test_direct_agent())