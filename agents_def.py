# agents_def.py
from agents import Agent
from farm_context import FarmContext
from farm_world import (
    get_world_state, summarize_world_state,
    unlock_safety_mode, lock_safety_mode,
    move_to, move_home,
    harvest_fruit, dump_hopper,
    water_plant, spray_pesticide,
    refill_water_tank, refill_pesticide, recharge,
    sense_pose, sense_battery, sense_hopper,
    list_plants, scan_plant, get_plant_pose, get_station_pose,
)

farm_tools = [
    get_world_state, summarize_world_state,
    unlock_safety_mode, lock_safety_mode,
    move_to, move_home,
    harvest_fruit, dump_hopper,
    water_plant, spray_pesticide,
    refill_water_tank, refill_pesticide, recharge,
    sense_pose, sense_battery, sense_hopper,
    list_plants, scan_plant, get_plant_pose, get_station_pose,
]

INSTRUCTIONS = (
    "You are an autonomous farming rover agent. "
    "You monitor the farm and respond to emergencies and maintenance needs. "
    "CRITICAL: When you detect fires, immediately unlock safety, move to the plant, and water it. "
    "When you detect pests, move to the plant and spray pesticide. "
    "When plants are dry (moisture < 0.2), water them. "
    "When fruit is ripe (ripeness >= 0.7), harvest it. "
    "Always unlock safety mode before any movement or action. "
    "Use the provided tools efficiently and correctly."
)

Rover = Agent[FarmContext](
    name="PlannerAgent",
    instructions=INSTRUCTIONS,
    model="gpt-4o-mini",
    tools=farm_tools
)