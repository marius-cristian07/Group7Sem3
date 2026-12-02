"""Initialize a private binding file and register its public identity and token locally."""
import argparse
import json
from pathlib import Path
import secrets
import subprocess

parser = argparse.ArgumentParser()
parser.add_argument("kind", choices=("physical","mock"))
parser.add_argument("device_id")
parser.add_argument("desk_id")
parser.add_argument("backend_url")
args = parser.parse_args()
if args.kind == "physical" and args.backend_url != "http://localhost:8000":
    raise SystemExit("The physical USB bridge uses http://localhost:8000.")
root = Path(__file__).resolve().parents[1]
file = root / ".local" / (args.kind + ".json")
file.parent.mkdir(exist_ok=True)
if not file.exists():
    data = vars(args) | {"token":secrets.token_urlsafe(32)}
    if args.kind == "physical":
        data.update(serial_port="auto")
    with file.open("x", encoding="utf8") as out:
        json.dump(data,out,indent=2)
data = json.loads(file.read_text(encoding="utf-8-sig"))
if any(data[k] != getattr(args, k) for k in ("device_id", "desk_id", "kind")):
    raise SystemExit("Local binding differs. Check the existing private file.")
if args.kind == "physical":
    # Upgrade existing Wi-Fi profiles without rotating the registered token.
    data["backend_url"] = args.backend_url
    data.setdefault("serial_port", "auto")
    data.pop("wifi_ssid", None)
    data.pop("wifi_password", None)
elif data["backend_url"] != args.backend_url:
    raise SystemExit("The mock backend URL differs from its existing binding.")
binding = {k:data[k] for k in ("kind","device_id","desk_id","token")}
subprocess.run(["docker","compose","exec","-T","backend","python","-m","src.device_admin","provision"],
               input=json.dumps(binding),text=True,cwd=root,check=True)
if args.kind == "physical":
    temporary = file.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")
    temporary.replace(file)
