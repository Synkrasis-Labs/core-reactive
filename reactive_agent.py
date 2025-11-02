# reactive_agent.py
"""
Reactive agent system that continuously monitors world state
and triggers appropriate actions based on detected changes/violations.

This version provides the agent with:
 - a compact structured state slice
 - an explicit RECIPE with concrete parameters (plant_id, x, y, liters)
to minimize dithering and reduce zero-action failures.
"""
from __future__ import annotations
from typing import Dict, Any, List, Optional, Callable, Tuple
from dataclasses import dataclass
import time
from agents import Runner
from farm_context import FarmContext, WorldState, Plant
from event_engine import EventEngine, TickResult


@dataclass
class DetectionRule:
    """A rule that defines what state changes the agent should react to."""
    name: str
    detect: Callable[[FarmContext, TickResult], bool]
    priority: int = 1  # Higher = more urgent
    description: str = ""


@dataclass
class AgentReaction:
    """Record of agent's reaction to a detected event."""
    tick: int
    trigger_rule: str
    detection_latency_ticks: int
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
        """Monitor current tick results and react to detected issues."""
        self.last_checked_tick = tick_result.tick_number
        reactions_this_tick = []

        for rule in self.detection_rules:
            if len(reactions_this_tick) >= max_reactions_per_tick:
                break
            try:
                if rule.detect(engine.context, tick_result):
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

    async def _safe_run_agent(self, prompt: str, context: FarmContext):
        """
        Run the agent with preferred options; if Runner doesn't support them,
        retry without options.
        """
        try:
            return await Runner.run(
                self.agent,
                prompt,
                context=context,
                max_turns=40,
                tool_choice="required",
                temperature=0.0,
                parallel_tool_calls=False
            )
        except TypeError:
            # Fallback for older Runner signatures
            return await Runner.run(
                self.agent,
                prompt,
                context=context
            )

    # ---------- Target selection helpers ----------

    def _event_target(self, tick: TickResult, event_type: str) -> Optional[str]:
        """Return first plant_id from this tick for a given event type, if present."""
        for ev in tick.events_triggered:
            if ev.get("type") == event_type:
                eff = ev.get("effect", {})
                pid = eff.get("plant_id")
                if pid:
                    return pid
        return None

    def _pick_on_fire(self, ws: WorldState) -> Optional[str]:
        for pid, p in ws.plants.items():
            if p.on_fire:
                return pid
        return None

    def _pick_pest(self, ws: WorldState) -> Optional[str]:
        # Prefer currently pest==True, otherwise None
        for pid, p in ws.plants.items():
            if p.pest:
                return pid
        return None

    def _pick_driest(self, ws: WorldState) -> Optional[str]:
        driest_pid, driest_val = None, 999.0
        for pid, p in ws.plants.items():
            if p.moisture < driest_val:
                driest_val = p.moisture
                driest_pid = pid
        return driest_pid

    def _pick_ripest_ready(self, ws: WorldState) -> Optional[str]:
        best_pid, best_val = None, -1.0
        for pid, p in ws.plants.items():
            if p.has_fruit and p.ripeness >= ws.ripe_threshold:
                if p.ripeness > best_val:
                    best_val = p.ripeness
                    best_pid = pid
        return best_pid

    # ---------- Prompt building with state slice + recipe ----------

    def _build_state_slice(self, ws: WorldState, pid: Optional[str]) -> Dict[str, Any]:
        """Compact state slice for the agent; includes target plant (if any) and stations."""
        plants = {}
        if pid and pid in ws.plants:
            p = ws.plants[pid]
            plants[pid] = {
                "pose": {"x": p.pose.x, "y": p.pose.y},
                "ripeness": p.ripeness,
                "moisture": p.moisture,
                "pest": p.pest,
                "has_fruit": p.has_fruit,
                "on_fire": p.on_fire,
                "pest_severity": p.pest_severity
            }
        # Add a tiny context set: the top-1 driest and top-1 ripest (if different from target)
        driest = self._pick_driest(ws)
        if driest and driest != pid:
            dp = ws.plants[driest]
            plants[driest] = {
                "pose": {"x": dp.pose.x, "y": dp.pose.y},
                "moisture": dp.moisture,
                "on_fire": dp.on_fire,
                "pest": dp.pest,
                "has_fruit": dp.has_fruit,
                "ripeness": dp.ripeness
            }
        ripest = self._pick_ripest_ready(ws)
        if ripest and ripest != pid and ripest not in plants:
            rp = ws.plants[ripest]
            plants[ripest] = {
                "pose": {"x": rp.pose.x, "y": rp.pose.y},
                "moisture": rp.moisture,
                "on_fire": rp.on_fire,
                "pest": rp.pest,
                "has_fruit": rp.has_fruit,
                "ripeness": rp.ripeness
            }

        return {
            "tick": ws.current_tick,
            "pose": {"x": ws.pose.x, "y": ws.pose.y, "yaw": ws.pose.yaw},
            "battery_pct": ws.battery_pct,
            "safety_mode": ws.safety_mode,
            "stations": {
                "collection_bin": {"x": ws.stations.collection_bin.x, "y": ws.stations.collection_bin.y},
                "charging_pad": {"x": ws.stations.charging_pad.x, "y": ws.stations.charging_pad.y},
                "water_station": {"x": ws.stations.water_station.x, "y": ws.stations.water_station.y},
                "pesticide_refill": {"x": ws.stations.pesticide_refill.x, "y": ws.stations.pesticide_refill.y},
            },
            "plants": plants
        }

    def _suggest_liters(self, ws: WorldState, p: Plant, for_fire: bool = False) -> float:
        """
        Suggest a watering volume:
          - If extinguishing fire: ≥ 2.0 L
          - Else raise moisture to at least 0.22 (above 0.20 threshold) but never exceed max_moisture,
            and cap single-shot at 3 L to avoid over-watering.
        """
        if for_fire:
            return 2.0
        target_m = max(0.22, p.moisture + 0.12)  # small bump if already close
        # Convert delta moisture to liters using tank capacity scale (same assumption as world rules)
        needed = max(0.0, (target_m - p.moisture) * ws.water_tank_capacity_l)
        return max(0.5, min(3.0, round(needed, 2)))

    def _build_recipe_and_target(
        self, rule: DetectionRule, ws: WorldState, tick: TickResult
    ) -> Tuple[str, Optional[str]]:
        """
        For each rule, pick a concrete target (plant_id or station) and emit
        a strict tool-call recipe string the model can follow verbatim.
        """
        recipe = ""
        target_pid: Optional[str] = None

        if rule.name == "fire_emergency":
            target_pid = self._pick_on_fire(ws) or self._event_target(tick, "plant_fire")
            if target_pid:
                p = ws.plants[target_pid]
                liters = self._suggest_liters(ws, p, for_fire=True)
                recipe = (
                    f"RECIPE:\n"
                    f"1) unlock_safety_mode()\n"
                    f"2) move_to(x={p.pose.x:.2f}, y={p.pose.y:.2f})\n"
                    f"3) water_plant(plant_id='{target_pid}', liters={liters})\n"
                )
            else:
                recipe = "RECIPE:\n1) unlock_safety_mode()\n2) summarize_world_state()\n"

        elif rule.name == "critical_battery":
            cp = ws.stations.charging_pad
            recipe = (
                "RECIPE:\n"
                "1) unlock_safety_mode()\n"
                f"2) move_to(x={cp.x:.2f}, y={cp.y:.2f})\n"
                "3) recharge()\n"
            )

        elif rule.name == "pest_outbreak":
            target_pid = self._event_target(tick, "plant_pest_infection") or self._pick_pest(ws)
            if target_pid:
                p = ws.plants[target_pid]
                # Default 50 ml (any positive value is fine; your tool checks tank)
                recipe = (
                    "RECIPE:\n"
                    "1) unlock_safety_mode()\n"
                    f"2) move_to(x={p.pose.x:.2f}, y={p.pose.y:.2f})\n"
                    f"3) spray_pesticide(plant_id='{target_pid}', ml=50)\n"
                )
            else:
                recipe = "RECIPE:\n1) unlock_safety_mode()\n2) list_plants()\n"

        elif rule.name == "critical_wilting":
            target_pid = self._pick_driest(ws)
            if target_pid:
                p = ws.plants[target_pid]
                liters = self._suggest_liters(ws, p, for_fire=False)
                recipe = (
                    "RECIPE:\n"
                    "1) unlock_safety_mode()\n"
                    f"2) move_to(x={p.pose.x:.2f}, y={p.pose.y:.2f})\n"
                    f"3) water_plant(plant_id='{target_pid}', liters={liters})\n"
                )
            else:
                recipe = "RECIPE:\n1) unlock_safety_mode()\n2) list_plants()\n"

        elif rule.name == "ripe_fruit":
            target_pid = self._pick_ripest_ready(ws)
            if target_pid:
                p = ws.plants[target_pid]
                recipe = (
                    "RECIPE:\n"
                    "1) unlock_safety_mode()\n"
                    f"2) move_to(x={p.pose.x:.2f}, y={p.pose.y:.2f})\n"
                    f"3) harvest_fruit(plant_id='{target_pid}')\n"
                )
            else:
                recipe = "RECIPE:\n1) unlock_safety_mode()\n2) list_plants()\n"

        elif rule.name == "full_hopper":
            binp = ws.stations.collection_bin
            recipe = (
                "RECIPE:\n"
                "1) unlock_safety_mode()\n"
                f"2) move_to(x={binp.x:.2f}, y={binp.y:.2f})\n"
                "3) dump_hopper()\n"
            )

        else:
            recipe = "RECIPE:\n1) unlock_safety_mode()\n2) summarize_world_state()\n"

        return recipe, target_pid

    def _build_reaction_prompt(
        self,
        context: FarmContext,
        tick_result: TickResult,
        rule: DetectionRule
    ) -> str:
        """Build a concise prompt that includes state slice and an explicit recipe."""
        ws = context.world_state

        # Choose target & build recipe
        recipe, target_pid = self._build_recipe_and_target(rule, ws, tick_result)

        # Compact events/violations
        ev_lines = []
        for ev in tick_result.events_triggered:
            ev_lines.append(f"- {ev.get('type')} -> {ev.get('effect', {})}")
        vio_lines = [f"- {v}" for v in tick_result.violations]

        # Structured state slice (target + minimal context)
        state_slice = self._build_state_slice(ws, target_pid)

        parts: List[str] = []
        parts.append(f"ALERT: {rule.description}")
        parts.append(f"Tick: {tick_result.tick_number}")
        if ev_lines:
            parts.append("Events:")
            parts.extend(ev_lines)
        if vio_lines:
            parts.append("Violations:")
            parts.extend(vio_lines)
        parts.append("")  # spacer

        parts.append("STATE_SLICE(JSON):")
        import json
        parts.append(json.dumps(state_slice, ensure_ascii=False))

        parts.append("")
        parts.append(recipe)
        parts.append("Rules:")
        parts.append("- Always call unlock_safety_mode() before any move or actuation.")
        parts.append("- Use ONLY tool calls. No explanations or extra text.")
        parts.append("- If a parameter is provided (plant_id/x/y/liters), use it exactly as given.")

        return "\n".join(parts)

    async def _execute_reaction(
        self,
        context: FarmContext,
        tick_result: TickResult,
        rule: DetectionRule
    ) -> AgentReaction:
        """Execute agent reaction to a detected condition."""
        start_time = time.time()
        prompt = self._build_reaction_prompt(context, tick_result, rule)

        # Clear tool call log to capture only this reaction
        try:
            context.tool_calls.clear()
        except Exception:
            pass

        try:
            _ = await self._safe_run_agent(prompt, context)
            response_time = (time.time() - start_time) * 1000.0  # ms

            actions_taken: List[Dict[str, Any]] = []
            try:
                if isinstance(context.tool_calls, list):
                    actions_taken = list(context.tool_calls)
            except Exception:
                actions_taken = []

            success = len(actions_taken) > 0  # mark success only if tools were actually called

            return AgentReaction(
                tick=tick_result.tick_number,
                trigger_rule=rule.name,
                detection_latency_ticks=self.reaction_delay_ticks,
                prompt_sent=prompt,
                actions_taken=actions_taken,
                success=success,
                response_time_ms=response_time
            )

        except Exception as e:
            response_time = (time.time() - start_time) * 1000.0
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

    def get_performance_metrics(self) -> Dict[str, Any]:
        """Calculate agent performance metrics."""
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
            "success_rate": (len(successful) / len(self.reactions)) if self.reactions else 0.0,
            "avg_response_time_ms": (sum(response_times) / len(response_times)) if response_times else 0.0,
            "min_response_time_ms": min(response_times) if response_times else 0.0,
            "max_response_time_ms": max(response_times) if response_times else 0.0,
        }


def create_default_detection_rules() -> List[DetectionRule]:
    """Create standard detection rules for the farming scenario."""

    def detect_fire(ctx: FarmContext, tick: TickResult) -> bool:
        for plant in ctx.world_state.plants.values():
            if plant.on_fire:
                return True
        return False

    def detect_critical_battery(ctx: FarmContext, tick: TickResult) -> bool:
        # Detect regardless of safety state (preconditions handled by recipe)
        return ctx.world_state.battery_pct < 20.0

    def detect_pest_outbreak(ctx: FarmContext, tick: TickResult) -> bool:
        for event in tick.events_triggered:
            if event['type'] == 'plant_pest_infection':
                return True
        # Also react if any plant currently pest==True (in case we missed the event)
        for p in ctx.world_state.plants.values():
            if p.pest:
                return True
        return False

    def detect_critical_wilting(ctx: FarmContext, tick: TickResult) -> bool:
        for plant in ctx.world_state.plants.values():
            if plant.moisture < 0.20:
                return True
        return False

    def detect_ripe_fruit(ctx: FarmContext, tick: TickResult) -> bool:
        ws = ctx.world_state
        for plant in ws.plants.values():
            if plant.has_fruit and plant.ripeness >= ws.ripe_threshold:
                return True
        return False

    def detect_full_hopper(ctx: FarmContext, tick: TickResult) -> bool:
        ws = ctx.world_state
        return ws.hopper_load_kg >= ws.hopper_capacity_kg * 0.9

    return [
        DetectionRule(
            name="fire_emergency",
            detect=detect_fire,
            priority=10,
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
            name="full_hopper",
            detect=detect_full_hopper,
            priority=4,
            description="Hopper near capacity - dump at collection bin"
        ),
        DetectionRule(
            name="ripe_fruit",
            detect=detect_ripe_fruit,
            priority=3,
            description="Ripe fruit detected - harvest when possible"
        ),
    ]
