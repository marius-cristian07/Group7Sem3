"""Initialize a fresh clone or fill missing Stage 1 settings in a Stage 0 clone."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import tempfile


ROOT = Path(__file__).resolve().parents[1]
KEY_FILE = ROOT / ".local/api_keys.json"
ENV_FILE = ROOT / ".env"


def assign(text, name, value):
    """Set NAME=value in .env text, adding the line if it is missing."""
    line = f"{name}={value}"
    if re.search(rf"^{name}=", text, flags=re.MULTILINE):
        return re.sub(rf"^{name}=.*$", lambda _: line, text, flags=re.MULTILINE)
    return text.rstrip("\n") + ("\n" if text else "") + line + "\n"


def configure(pico_mode=None):
    KEY_FILE.parent.mkdir(mode=0o700, exist_ok=True)
    env = ENV_FILE.read_text(encoding="utf-8") if ENV_FILE.exists() else ""
    template = (ROOT / ".env.example").read_text(encoding="utf-8")
    assignments = re.compile(r"^([A-Z_]+)=(.*)$", re.MULTILINE)
    existing = dict(assignments.findall(env))
    key = existing.get("SIMULATOR_API_KEY", "").strip().strip("\"'")
    if KEY_FILE.exists():
        keys = json.loads(KEY_FILE.read_text(encoding="utf-8"))
        if not isinstance(keys, list) or not keys or not all(isinstance(k, str) and k for k in keys):
            raise SystemExit("Expected a non-empty JSON array of development keys.")
        if key and key not in keys:
            raise SystemExit("The existing simulator key does not match the local JSON file.")
        key = key or keys[0]
    else:
        key = key or secrets.token_hex(32)
        with os.fdopen(os.open(KEY_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as file:
            json.dump([key], file)
    defaults = dict(assignments.findall(template))
    defaults.update(SIMULATOR_API_KEY=key, DB_PASSWORD=secrets.token_hex(32), APP_SECRET=secrets.token_hex(32))
    for name in defaults:
        if name.startswith('DEMO_') and name.endswith('_PASSWORD'):
            defaults[name] = secrets.token_urlsafe(24)
    result = env
    for name, value in defaults.items():
        if name not in existing:
            result = result.rstrip("\n") + ("\n" if result else "") + f"{name}={value}\n"
        elif not existing[name].strip():
            result = re.sub(rf"^{name}=[ \t]*$", lambda _: f"{name}={value}", result, flags=re.MULTILINE)
    if pico_mode:
        result = assign(result, "PICO_MODE", pico_mode)
        # The backend reads the shared Pico's ID and token from .env; the binding file is their source.
        binding = ROOT / ".local" / f"{pico_mode}.json"
        if binding.exists():
            data = json.loads(binding.read_text(encoding="utf-8-sig"))
            result = assign(result, "PICO_DEVICE_ID", data["device_id"])
            result = assign(result, "PICO_TOKEN", data["token"])
        else:
            result = assign(assign(result, "PICO_DEVICE_ID", ""), "PICO_TOKEN", "")
    if result != env:
        with tempfile.NamedTemporaryFile(mode="w", dir=KEY_FILE.parent, encoding="utf-8", delete=False) as file:
            file.write(result)
        os.replace(file.name, ENV_FILE)
    print("Local configuration ready.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pico-mode', choices=('mock', 'physical'), help='Select the single shared warning device')
    configure(parser.parse_args().pico_mode)
