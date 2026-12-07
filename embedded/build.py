import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess

# the text shown by help
HELP = """Build the PicoBricks firmware: python embedded/build.py [--bench]

The device ID built into the firmware is PICO_DEVICE_ID from .env (default picobricks, as in compose.yaml).
The Pico SDK and toolchain come from PICO_SDK_PATH and PICO_TOOLCHAIN_PATH, or else from ~/.pico-sdk
(where the VS Code Raspberry Pi Pico extension installs them). cmake and ninja are taken from ~/.pico-sdk
if present, otherwise from PATH.
"""

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "embedded"
LOCAL = ROOT / ".local"
SDK = Path.home() / ".pico-sdk"
DEFAULT_DEVICE_ID = "picobricks"


# a setting from the environment then the env file then the default
def env_value(name, default):
    if os.environ.get(name):
        return os.environ[name]
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.strip().partition("=")
            if sep and key == name and value.strip():
                return value.strip().strip("\"'")
    return default


# finds a program in the given folders or on the path
def tool(name, *folders):
    for folder in folders:
        found = shutil.which(name, path=str(folder))
        if found:
            return found
    found = shutil.which(name)
    if not found:
        raise SystemExit(f"{name} not found: install the Pico SDK tools or put {name} on PATH.")
    return found


def toolchain():
    return Path(os.environ.get("PICO_TOOLCHAIN_PATH") or SDK / "toolchain" / "15_2_Rel1")


# writes the pico id into a small header the firmware is built with
# only rewritten when it changes so builds stay quick
def write_device_header():
    device_id = env_value("PICO_DEVICE_ID", DEFAULT_DEVICE_ID)
    if not re.fullmatch(r"[A-Za-z0-9]{1,64}", device_id):
        raise SystemExit("PICO_DEVICE_ID must be 1 to 64 letters and digits.")
    header = LOCAL / "pico_local.h"
    text = f'#define DEVICE_ID "{device_id}"'
    LOCAL.mkdir(exist_ok=True)
    if not header.exists() or header.read_text(encoding="utf-8") != text:
        header.write_text(text, encoding="utf-8")


# configures and builds the firmware or the bench with cmake and ninja
def build(bench=False, build_dir=LOCAL / "firmware"):
    if not bench:
        write_device_header()
    environment = dict(os.environ, PICO_SDK_PATH=os.environ.get("PICO_SDK_PATH") or str(SDK / "sdk" / "2.3.1"),
                       PICO_TOOLCHAIN_PATH=str(toolchain()))
    cmake = tool("cmake", SDK / "cmake" / "v4.3.4" / "bin")
    ninja = tool("ninja", SDK / "ninja" / "v1.13.2")
    configure = [cmake, "-S", str(HERE), "-B", str(build_dir), "-G", "Ninja", f"-DCMAKE_MAKE_PROGRAM={ninja}",
                 "-DCMAKE_BUILD_TYPE=Release"]
    picotool = SDK / "picotool" / "2.3.1" / "picotool"
    if picotool.exists():
        configure.append(f"-Dpicotool_DIR={picotool}")
    subprocess.run(configure, env=environment, check=True)
    target = "picobricks_bench" if bench else "smartoffice"
    subprocess.run([cmake, "--build", str(build_dir), "--target", target, "--parallel", "6"],
                   env=environment, check=True)
    return build_dir


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bench", action="store_true", help="Build the hardware bring-up bench instead")
    parser.add_argument("--build-dir", type=Path, default=LOCAL / "firmware")
    arguments = parser.parse_args()
    try:
        build(arguments.bench, arguments.build_dir)
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode)
