# starts the supplied simulator without changing its code
import os
import random
import runpy
import sys

sys.path.insert(0, "simulator")
# a fixed seed so every fresh start has the same seven desk ids
random.seed("smartoffice")
# desk errors come from the environment and are off by default
# collision is checked each second a desk moves and power off every five seconds
sys.argv = ["simulator/main.py", *sys.argv[1:],
            "--desk-collision-chance", os.environ.get("SIMULATOR_COLLISION_CHANCE") or "0",
            "--desk-poweroff-chance", os.environ.get("SIMULATOR_POWEROFF_CHANCE") or "0"]
runpy.run_path("simulator/main.py", run_name="__main__")
