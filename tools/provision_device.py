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
root = Path(__file__).resolve().parents[1]
file = root / ".local" / (args.kind + ".json")
file.parent.mkdir(exist_ok=True)
if not file.exists():
    data = vars(args) | {"token":secrets.token_urlsafe(32)}
    if args.kind == "physical":
        data.update(wifi_ssid="",wifi_password="")
    with file.open("x", encoding="utf8") as out:
        json.dump(data,out,indent=2)
data = json.loads(file.read_text(encoding="utf-8-sig"))
if any(data[k] != v for k,v in vars(args).items()):
    raise SystemExit("Local binding differs. Check the existing private file.")
binding = {k:data[k] for k in ("kind","device_id","desk_id","token")}
subprocess.run(["docker","compose","exec","-T","backend","python","-m","src.device_admin","provision"],
               input=json.dumps(binding),text=True,cwd=root,check=True)
