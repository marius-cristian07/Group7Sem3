"""Local operator interface. Read provisioning credentials from stdin."""
import argparse
import asyncio
import json
import sys

from src.repositories.database import Database
from src.repositories.events import EventRepository
from src.services.devices import Devices, WARNING, NUDGE


async def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("provision")
    issue = commands.add_parser("diagnostic")
    issue.add_argument("desk")
    issue.add_argument("kind", choices=[WARNING, NUDGE])
    issue.add_argument("seconds", type=int)
    commands.add_parser("status").add_argument("device_id")
    args = parser.parse_args()
    database = Database()
    devices = Devices(EventRepository(database.sessions))
    try:
        if args.command == "provision":
            data = json.load(sys.stdin)
            await devices.provision(data["device_id"], data["desk_id"], data["kind"], data["token"])
            print("Device provisioned.")
        elif args.command == "diagnostic":
            print(json.dumps(await devices.issue_diagnostic(args.desk, args.kind, args.seconds)))
        else:
            print(json.dumps(await devices.status(args.device_id), default=str))
    finally:
        await database.engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
