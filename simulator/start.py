"""Starts the supplied simulator (vendor/, unedited) the SmartOffice way.

- A fixed random seed, so every fresh start has the same seven desks: the simulator invents IDs for the
  desks beyond its two built-in ones, and the backend keeps every desk it has ever seen.
- Desk errors from the environment, off by default: SIMULATOR_COLLISION_CHANCE (percent, checked every
  second a desk moves) and SIMULATOR_POWEROFF_CHANCE (percent, checked every 5 s).
"""
import os
import random
import runpy
import sys

sys.path.insert(0, "simulator")
random.seed("smartoffice")
sys.argv = ["simulator/main.py", *sys.argv[1:],
            "--desk-collision-chance", os.environ.get("SIMULATOR_COLLISION_CHANCE") or "0",
            "--desk-poweroff-chance", os.environ.get("SIMULATOR_POWEROFF_CHANCE") or "0"]
runpy.run_path("simulator/main.py", run_name="__main__")
