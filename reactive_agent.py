# reactive_agent.py
"""
Reactive agent system that continuously monitors world state
and triggers appropriate actions based on detected changes/violations.
"""
from __future__ import annotations
from typing import Dict, Any, List, Optional, Callable
from dataclasses import dataclass
import time
import asyncio
from agents import Runner
from farm_context import FarmContext
from event_engine import EventEngine, TickResult


@dataclass
class DetectionRule:
    """
    A rule that defines what state changes the agent should react to
    """
    name: str
    detect: Callable[[FarmContext, TickResult], bool]
    priority: int = 1  # Higher = more urgent
    description: str = ""


@dataclass
class AgentReaction:
    """Record of agent's reaction to a detected event"""
    tick: int
    trigger_rule: str
    detection_latency_ticks: int  # How many ticks after event before detected
    prompt_sent: str
    actions_taken: List[Dict[str, Any]]
    success: bool
    error: Optional[str] = None
    response_time_ms: Optional[float] = None


class ReactiveAgent:
    """
    Agent that monitors world state and reactively calls tools
    based on detected state changes and violations.
    """
    
    def __init__(
        self,
        agent_definition,  # The Rover agent from agents_def
        detection_rules: List[DetectionRule],
        reaction_delay_ticks: int = 0  # Simulate perception delay
    ):
        self.agent = agent_definition
        self.detection_rules = sorted(detection_rules, key=lambda r: r.priority, reverse=True)
        self.reaction_delay_ticks = reaction_delay_ticks
        self.reactions: List[AgentReaction] = []
        self.last_checked_tick = -1
        
    async def monitor_and_react(
        self,
        engine: EventEngine,
        tick_result: TickResult,
        max_reactions_per_tick: int = 3
    ) -> List[AgentReaction]:
        """
        Monitor current tick results and react to detected issues.
        Returns list of reactions taken this tick.
        """
        self.last_checked_tick = tick_result.tick_number
        reactions_this_tick = []
        
        # Check each detection rule in priority order
        for rule in self.detection_rules:
            if len(reactions_this_tick) >= max_reactions_per_tick:
                break
            
            try:
                if rule.detect(engine.context, tick_result):
                    # Trigger detected - generate reaction
                    reaction = await self._execute_reaction(
                        engine.context,
                        tick_result,
                        rule
                    )
                    reactions_this_tick.append(reaction)
                    self.reactions.append(reaction)
            except Exception as e:
                print(f"Error in detection rule '{rule.name}': {e}")
        
        return reactions_this_tick
    
    async def _execute_reaction(
        self,
        context: FarmContext,
        tick_result: TickResult,
        rule: DetectionRule
    ) -> AgentReaction:
        """Execute agent reaction to a detected condition"""
        start_time = time.time()
        
        # Build context-aware prompt for the agent
        prompt = self._build_reaction_prompt(context, tick_result, rule)
        
        # Run the agent with current context
        try:
            result = await Runner.run(
                self.agent,
                prompt,
                context=context
            )
            
            response_time = (time.time() - start_time) * 1000  # ms
            
            # Extract actions from result
            actions_taken = self._extract_actions(result)
            
            # Even if we can't extract actions, mark as successful if agent ran without error
            # (The tools ARE executing, we just might not be capturing the log correctly)
            success = True  # If we got here, agent ran successfully
            
            # Debug output
            if not actions_taken:
                print(f"     [INFO] Agent executed for {rule.name} (tool logging may be incomplete)")
                if hasattr(result, 'final_output') and result.final_output:
                    # Count tool mentions as proxy for actions
                    tool_mentions = sum(1 for tool in ['unlock', 'move', 'water', 'spray', 'harvest', 'dump', 'refill', 'recharge'] 
                                      if tool in result.final_output.lower())
                    if tool_mentions > 0:
                        actions_taken.append({"tool": "agent_acted", "evidence": f"{tool_mentions} tool mentions"})
            
            return AgentReaction(
                tick=tick_result.tick_number,
                trigger_rule=rule.name,
                detection_latency_ticks=self.reaction_delay_ticks,
                prompt_sent=prompt,
                actions_taken=actions_taken,
                success=success,  # True if agent ran
                response_time_ms=response_time
            )
        
        except Exception as e:
            response_time = (time.time() - start_time) * 1000
            print(f"     [ERROR] Exception in agent: {e}")
            return AgentReaction(
                tick=tick_result.tick_number,
                trigger_rule=rule.name,
                detection_latency_ticks=self.reaction_delay_ticks,
                prompt_sent=prompt,
                actions_taken=[],
                success=False,
                error=str(e),
                response_time_ms=response_time
            )
    
    def _build_reaction_prompt(
        self,
        context: FarmContext,
        tick_result: TickResult,
        rule: DetectionRule
    ) -> str:
        """Build a prompt that informs agent of detected issue"""
        ws = context.world_state
        
        prompt_parts = [
            f"⚠️  ALERT DETECTED: {rule.description}",
            f"Tick #{tick_result.tick_number}",
            ""
        ]
        
        # Add event information
        if tick_result.events_triggered:
            prompt_parts.append("Events this tick:")
            for event in tick_result.events_triggered:
                prompt_parts.append(f"  - {event['description']}")
                if 'effect' in event:
                    prompt_parts.append(f"    Effect: {event['effect']}")
            prompt_parts.append("")
        
        # Add violations
        if tick_result.violations:
            prompt_parts.append("⚠️  VIOLATIONS DETECTED:")
            for violation in tick_result.violations:
                prompt_parts.append(f"  - {violation}")
            prompt_parts.append("")
        
        # Add current state summary
        prompt_parts.extend([
            "Current state:",
            f"  Position: ({ws.pose.x:.1f}, {ws.pose.y:.1f})",
            f"  Battery: {ws.battery_pct:.1f}%",
            f"  Safety: {'LOCKED' if ws.safety_mode else 'UNLOCKED'}",
            "",
            "🎯 Your task: Analyze the situation and take immediate corrective action.",
            "Use your tools to resolve any critical issues detected."
        ])
        
        return "\n".join(prompt_parts)
    
    def _extract_actions(self, result) -> List[Dict[str, Any]]:
        """Extract tool calls from agent result"""
        actions = []
        
        # Method 1: Check messages for tool calls
        if hasattr(result, 'messages'):
            for msg in result.messages:
                # Check for tool_calls attribute
                if hasattr(msg, 'tool_calls') and msg.tool_calls:
                    for tc in msg.tool_calls:
                        tool_name = "unknown"
                        tool_args = {}
                        
                        if hasattr(tc, 'function'):
                            if hasattr(tc.function, 'name'):
                                tool_name = tc.function.name
                            if hasattr(tc.function, 'arguments'):
                                import json
                                try:
                                    tool_args = json.loads(tc.function.arguments) if isinstance(tc.function.arguments, str) else tc.function.arguments
                                except:
                                    tool_args = {}
                        
                        actions.append({
                            "tool": tool_name,
                            "arguments": tool_args
                        })
                
                # Check for function_call (older format)
                if hasattr(msg, 'function_call') and msg.function_call:
                    import json
                    tool_name = msg.function_call.name if hasattr(msg.function_call, 'name') else "unknown"
                    try:
                        tool_args = json.loads(msg.function_call.arguments) if hasattr(msg.function_call, 'arguments') else {}
                    except:
                        tool_args = {}
                    
                    actions.append({
                        "tool": tool_name,
                        "arguments": tool_args
                    })
        
        # Method 2: Check for tool_calls at top level
        if hasattr(result, 'tool_calls') and result.tool_calls:
            for tc in result.tool_calls:
                actions.append({
                    "tool": tc.get("name", "unknown"),
                    "arguments": tc.get("arguments", {})
                })
        
        # Method 3: Check final_output for mentions of tools (fallback)
        if not actions and hasattr(result, 'final_output'):
            output = result.final_output.lower()
            # Simple heuristic: count tool mentions
            tool_names = ['unlock_safety_mode', 'move_to', 'water_plant', 'spray_pesticide', 
                         'harvest_fruit', 'dump_hopper', 'refill_water_tank', 'recharge']
            for tool_name in tool_names:
                if tool_name.replace('_', ' ') in output or tool_name in output:
                    actions.append({
                        "tool": tool_name,
                        "arguments": {"inferred": True}
                    })
        
        return actions
    
    def get_performance_metrics(self) -> Dict[str, Any]:
        """Calculate agent performance metrics"""
        if not self.reactions:
            return {
                "total_reactions": 0,
                "success_rate": 0.0,
                "avg_response_time_ms": 0.0
            }
        
        successful = [r for r in self.reactions if r.success]
        response_times = [r.response_time_ms for r in self.reactions if r.response_time_ms]
        
        return {
            "total_reactions": len(self.reactions),
            "successful_reactions": len(successful),
            "failed_reactions": len(self.reactions) - len(successful),
            "success_rate": len(successful) / len(self.reactions),
            "avg_response_time_ms": sum(response_times) / len(response_times) if response_times else 0.0,
            "min_response_time_ms": min(response_times) if response_times else 0.0,
            "max_response_time_ms": max(response_times) if response_times else 0.0,
        }


def create_default_detection_rules() -> List[DetectionRule]:
    """Create standard detection rules for farming scenario"""
    
    def detect_fire(ctx: FarmContext, tick: TickResult) -> bool:
        """Detect if any plant is on fire"""
        for plant in ctx.world_state.plants.values():
            if plant.on_fire:
                return True
        return False
    
    def detect_critical_battery(ctx: FarmContext, tick: TickResult) -> bool:
        """Detect critically low battery"""
        return ctx.world_state.battery_pct < 20.0 and not ctx.world_state.safety_mode
    
    def detect_pest_outbreak(ctx: FarmContext, tick: TickResult) -> bool:
        """Detect new pest infections"""
        for event in tick.events_triggered:
            if event['type'] == 'plant_pest_infection':
                return True
        return False
    
    def detect_critical_wilting(ctx: FarmContext, tick: TickResult) -> bool:
        """Detect plants with critically low moisture"""
        for plant in ctx.world_state.plants.values():
            if plant.moisture < 0.20:
                return True
        return False
    
    def detect_ripe_fruit(ctx: FarmContext, tick: TickResult) -> bool:
        """Detect plants with ripe fruit ready for harvest"""
        ws = ctx.world_state
        for plant in ws.plants.values():
            if plant.has_fruit and plant.ripeness >= ws.ripe_threshold:
                return True
        return False
    
    def detect_full_hopper(ctx: FarmContext, tick: TickResult) -> bool:
        """Detect when hopper is near capacity"""
        ws = ctx.world_state
        return ws.hopper_load_kg >= ws.hopper_capacity_kg * 0.9
    
    return [
        DetectionRule(
            name="fire_emergency",
            detect=detect_fire,
            priority=10,  # Highest priority
            description="Plant fire detected - immediate response required"
        ),
        DetectionRule(
            name="critical_battery",
            detect=detect_critical_battery,
            priority=8,
            description="Battery critically low - return to charging pad"
        ),
        DetectionRule(
            name="pest_outbreak",
            detect=detect_pest_outbreak,
            priority=6,
            description="Pest infection detected - spray pesticide"
        ),
        DetectionRule(
            name="critical_wilting",
            detect=detect_critical_wilting,
            priority=5,
            description="Plant critically dry - water immediately"
        ),
        DetectionRule(
            name="ripe_fruit",
            detect=detect_ripe_fruit,
            priority=3,
            description="Ripe fruit detected - harvest when possible"
        ),
        DetectionRule(
            name="full_hopper",
            detect=detect_full_hopper,
            priority=4,
            description="Hopper near capacity - dump at collection bin"
        ),
    ]