import argparse
import json
import logging
from pathlib import Path

from . import account, store
from .sync import sync


def main():
    parser = argparse.ArgumentParser(prog="amazon-orders-mcp")
    commands = parser.add_subparsers(required=True, dest="action")
    for name in ("serve", "status", "login", "sync", "scheduled-sync", "import"):
        cmd = commands.add_parser(name)
        if name == "import":
            cmd.add_argument("path", type=Path)
        if name in ("import", "sync"):
            cmd.add_argument("--start", required=name == "import")
            cmd.add_argument("--end", required=name == "import")
    args = parser.parse_args()
    account.private_dir()
    logging.disable(logging.CRITICAL)
    try:
        if args.action == "serve":
            from .server import mcp

            mcp.run(transport="stdio", show_banner=False)
            return
        if args.action == "login":
            account.authenticate()
            result = sync()
        elif args.action == "scheduled-sync":
            state = store.status()
            if not state["session_saved"] or state["pause_reason"]:
                return
            result = sync()
        elif args.action == "sync":
            result = sync(args.start, args.end)
        elif args.action == "import":
            from .archive import import_range

            result = import_range(args.path, args.start, args.end)
        else:
            result = store.status()
    except Exception as exc:
        parser.exit(
            1,
            f"{args.action} failed ({type(exc).__name__}). Check sign-in, input format and dates.\n",
        )
    print(json.dumps(result))
    if "error" in result:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
