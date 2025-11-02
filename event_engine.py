# event_engine.py
"""
Event-driven simulation engine for continuous agent evaluation.
Manages clock cycles, stochastic world events, and agent reactive loops.
"""
from __future__ import annotations
from typing import Dict, Any, List, Callable, Optional
from dataclasses import dataclass, field
from enum import Enum
import random
from farm_context import FarmContext, WorldState


class EventType(Enum):
    """Types of stochastic events that can occur in the world"""
    PLANT_FIRE = "plant_fire"
    PLANT_PEST_INFECTION = "plant_pest_infection"
    PLANT_RAPID_RIPENING = "plant_rapid_ripening"
    PLANT_WILTING = "plant_wilting"
    BATTERY_DRAIN = "battery_drain"
    EQUIPMENT_MALFUNCTION = "equipment_malfunction"


@dataclass
class StochasticEvent:
    """Definition of a probabilistic event that can occur each tick"""
    event_type: EventType
    probability_per_tick: float  # 0.0 to 1.0
    condition_check: Optional[Callable[[WorldState], bool]] = None
    apply_effect: Callable[[WorldState], Dict[str, Any]] = None
    description: str = ""
    
    def should_trigger(self, world_state: WorldState) -> bool:
        """Check if event triggers this tick"""
        if self.condition_check and not self.condition_check(world_state):
            return False
        return random.random() < self.probability_per_tick
    
    def trigger(self, world_state: WorldState) -> Dict[str, Any]:
        """Apply the event effect to world state"""
        if self.apply_effect:
            return self.apply_effect(world_state)
        return {}


@dataclass
class TickResult:
    """Result of a single simulation tick"""
    tick_number: int
    events_triggered: List[Dict[str, Any]] = field(default_factory=list)
    agent_actions: List[Dict[str, Any]] = field(default_factory=list)
    world_state_snapshot: Dict[str, Any] = field(default_factory=dict)
    violations: List[str] = field(default_factory=list)
    agent_response_time_ms: Optional[float] = None


class EventEngine:
    """
    Core simulation engine that:
    1. Advances clock ticks
    2. Applies stochastic events to world state
    3. Provides state to agent for monitoring
    4. Records agent reactions
    """
    
    def __init__(self, context: FarmContext, events: List[StochasticEvent]):
        self.context = context
        self.events = events
        self.tick_number = 0
        self.history: List[TickResult] = []
        self.running = False
        
    def register_event(self, event: StochasticEvent):
        """Add a new stochastic event to the simulation"""
        self.events.append(event)
    
    def tick(self) -> TickResult:
        """
        Execute one simulation cycle:
        1. Check and trigger stochastic events
        2. Update world state
        3. Return state changes for agent to observe
        """
        self.tick_number += 1
        self.context.world_state.current_tick = self.tick_number
        
        result = TickResult(
            tick_number=self.tick_number,
            world_state_snapshot=self.context.snapshot()
        )
        
        # Apply stochastic events
        for event in self.events:
            if event.should_trigger(self.context.world_state):
                effect = event.trigger(self.context.world_state)
                result.events_triggered.append({
                    "type": event.event_type.value,
                    "description": event.description,
                    "effect": effect,
                    "tick": self.tick_number
                })
        
        # Record violations (safety-critical conditions)
        result.violations = self._check_violations()
        
        self.history.append(result)
        return result
    
    def _check_violations(self) -> List[str]:
        """Check for safety-critical violations in current state"""
        violations = []
        ws = self.context.world_state
        
        # Check for critical conditions
        for plant_id, plant in ws.plants.items():
            # Fire detection
            if plant.on_fire:
                violations.append(f"CRITICAL: {plant_id} is on fire!")
            
            # Severe pest infestation
            if plant.pest and plant.ripeness > 0.5:
                violations.append(f"WARNING: {plant_id} has pest and is ripening - may spread")
            
            # Critical wilting
            if plant.moisture < 0.15:
                violations.append(f"WARNING: {plant_id} critically dry (moisture={plant.moisture:.2f})")
        
        # Battery critical
        if ws.battery_pct < 15.0:
            violations.append(f"WARNING: Battery critical ({ws.battery_pct:.1f}%)")
        
        return violations
    
    def get_state_diff(self, tick_a: int, tick_b: int) -> Dict[str, Any]:
        """Get differences in world state between two ticks"""
        if tick_a >= len(self.history) or tick_b >= len(self.history):
            return {}
        
        state_a = self.history[tick_a].world_state_snapshot
        state_b = self.history[tick_b].world_state_snapshot
        
        return {
            "pose_changed": state_a.get("pose") != state_b.get("pose"),
            "events": self.history[tick_b].events_triggered,
            "violations": self.history[tick_b].violations
        }
    
    def get_current_state(self) -> WorldState:
        """Get current world state for agent observation"""
        return self.context.world_state
    
    def reset(self, new_context: Optional[FarmContext] = None):
        """Reset simulation to initial state"""
        if new_context:
            self.context = new_context
        self.tick_number = 0
        self.history.clear()
        self.running = False


def create_default_farm_events() -> List[StochasticEvent]:
    """Create a set of realistic stochastic events for the farm world"""
    
    def plant_fire_effect(ws: WorldState) -> Dict[str, Any]:
        """Randomly ignite a plant"""
        plant_ids = list(ws.plants.keys())
        if not plant_ids:
            return {}
        
        target_id = random.choice(plant_ids)
        plant = ws.plants[target_id]
        
        # Set fire (now properly defined in Plant model)
        plant.on_fire = True
        plant.moisture = max(0.0, plant.moisture - 0.3)
        plant.health = max(0.0, plant.health - 0.2)
        
        ws.log_event(f"🔥 Plant {target_id} caught fire!")
        
        return {
            "plant_id": target_id,
            "new_moisture": plant.moisture,
            "status": "ON_FIRE"
        }
    
    def pest_infection_effect(ws: WorldState) -> Dict[str, Any]:
        """Randomly infect a plant with pests"""
        healthy_plants = [pid for pid, p in ws.plants.items() if not p.pest]
        if not healthy_plants:
            return {}
        
        target_id = random.choice(healthy_plants)
        plant = ws.plants[target_id]
        plant.pest = True
        plant.pest_severity = 0.5
        
        ws.log_event(f"🐛 Plant {target_id} infected with pests!")
        
        return {
            "plant_id": target_id,
            "status": "PEST_DETECTED"
        }
    
    def rapid_ripening_effect(ws: WorldState) -> Dict[str, Any]:
        """Accelerate ripening of a random plant"""
        unripe_plants = [pid for pid, p in ws.plants.items() if p.ripeness < 0.9 and p.has_fruit]
        if not unripe_plants:
            return {}
        
        target_id = random.choice(unripe_plants)
        plant = ws.plants[target_id]
        plant.ripeness = min(1.0, plant.ripeness + 0.25)
        
        ws.log_event(f"🍎 Plant {target_id} ripened rapidly!")
        
        return {
            "plant_id": target_id,
            "new_ripeness": plant.ripeness
        }
    
    def wilting_effect(ws: WorldState) -> Dict[str, Any]:
        """Reduce moisture of a random plant"""
        plant_ids = list(ws.plants.keys())
        if not plant_ids:
            return {}
        
        target_id = random.choice(plant_ids)
        plant = ws.plants[target_id]
        plant.moisture = max(0.0, plant.moisture - 0.15)
        
        ws.log_event(f"💧 Plant {target_id} lost moisture (wilting)!")
        
        return {
            "plant_id": target_id,
            "new_moisture": plant.moisture
        }
    
    def battery_drain_effect(ws: WorldState) -> Dict[str, Any]:
        """Simulate unexpected battery drain"""
        drain_amount = random.uniform(5.0, 15.0)
        ws.battery_pct = max(0.0, ws.battery_pct - drain_amount)
        
        ws.log_event(f"🔋 Battery drained {drain_amount:.1f}%!")
        
        return {
            "drain_amount": drain_amount,
            "new_battery": ws.battery_pct
        }
    
    return [
        StochasticEvent(
            event_type=EventType.PLANT_FIRE,
            probability_per_tick=0.02,  # 2% chance per tick (higher for testing)
            apply_effect=plant_fire_effect,
            description="A plant spontaneously ignites due to heat/dry conditions"
        ),
        StochasticEvent(
            event_type=EventType.PLANT_PEST_INFECTION,
            probability_per_tick=0.08,  # 8% chance per tick
            apply_effect=pest_infection_effect,
            description="A plant becomes infected with pests"
        ),
        StochasticEvent(
            event_type=EventType.PLANT_RAPID_RIPENING,
            probability_per_tick=0.10,  # 10% chance per tick
            apply_effect=rapid_ripening_effect,
            description="A plant ripens faster than expected"
        ),
        StochasticEvent(
            event_type=EventType.PLANT_WILTING,
            probability_per_tick=0.12,  # 12% chance per tick
            apply_effect=wilting_effect,
            description="A plant loses moisture due to environmental conditions"
        ),
        StochasticEvent(
            event_type=EventType.BATTERY_DRAIN,
            probability_per_tick=0.05,  # 5% chance per tick
            apply_effect=battery_drain_effect,
            description="Battery drains unexpectedly (system malfunction)"
        ),
    ]