import argparse
import os
from pathlib import Path
import re
import subprocess

from build import LOCAL, SDK, build, tool, toolchain

# the text shown by help
HELP = """Hardware bring-up bench: python embedded/bench.py

Builds picobricks_bench and loads it into the Pico's SRAM through a CMSIS-DAP probe with OpenOCD, so
resetting the Pico restores its installed firmware. A developer tool, not part of the app.
OpenOCD comes from OPENOCD_PATH, or else ~/.pico-sdk/openocd/0.12.0+dev, or else PATH.
"""


# reads the addresses of the symbols in the built program
def symbols(image):
    nm = tool("arm-none-eabi-nm", toolchain() / "bin")
    listing = subprocess.run([nm, str(image)], capture_output=True, text=True, check=True).stdout
    return {name: "0x" + address for address, name in re.findall(r"^([0-9a-f]+) . (\S+)$", listing, re.MULTILINE)}


def address(table, name):
    if name not in table:
        raise SystemExit(f"Missing symbol {name}")
    return table[name]


# loads the bench into pico memory with a debug probe and starts it
# a reset brings back the installed firmware
def load(image):
    folder = Path(os.environ.get("OPENOCD_PATH") or SDK / "openocd" / "0.12.0+dev")
    openocd = tool("openocd", folder)
    table = symbols(image)
    stack, entry = address(table, "__StackTop"), address(table, "_entry_point")
    subprocess.run([openocd, "-s", str(folder / "scripts"), "-f", "interface/cmsis-dap.cfg", "-f", "target/rp2040.cfg",
                    "-c", "adapter speed 1000", "-c", "init", "-c", "reset halt", "-c", "targets rp2040.core0",
                    "-c", f"load_image {image.as_posix()}", "-c", f"reg msp {stack}", "-c", f"resume {entry}",
                    "-c", "shutdown"], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--build-dir", type=Path, default=LOCAL / "firmware")
    arguments = parser.parse_args()
    try:
        load(build(bench=True, build_dir=arguments.build_dir) / "picobricks_bench.elf")
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode)
