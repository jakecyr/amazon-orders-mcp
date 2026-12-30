"""Provision a managed outbound client after the owner creates a private tunnel."""

import getpass
import os
import re
import shutil
import subprocess
from pathlib import Path


def main():
    os.umask(0o077)
    cli = shutil.which("tunnel-client")
    server = Path.home() / ".local/bin/amazon-orders-mcp"
    if not cli or not server.is_file():
        raise SystemExit("Install tunnel-client and the local server first.")
    print("Use only a personal tunnel that nobody else can access.")
    tunnel = input("Private tunnel ID: ").strip()
    if not re.fullmatch(r"tunnel_[A-Za-z0-9_-]+", tunnel):
        raise SystemExit("Invalid tunnel ID.")
    root = Path.home() / ".local/share/amazon-orders-mcp"
    key = root / "tunnel.key"
    if not key.exists():
        secret = getpass.getpass("Runtime key with Tunnels Read + Use only: ").strip()
        if not secret or secret.startswith("sk-admin"):
            raise SystemExit("Use a restricted runtime key.")
        with key.open("x") as f:
            f.write(secret)
    if (
        key.is_symlink()
        or key.stat().st_mode & 0o077
        or key.stat().st_uid != os.getuid()
    ):
        raise SystemExit("Check key permissions.")
    alias = "amazon-orders"
    subprocess.run(
        [
            cli,
            "runtimes",
            "connect",
            "--alias",
            alias,
            "--profile",
            alias,
            "--tunnel-id",
            tunnel,
            "--runtime-api-key",
            f"file:{key}",
            "--mcp-command",
            f"{server} serve",
        ],
        check=True,
    )
    subprocess.run([cli, "runtimes", "status", alias], check=True)


if __name__ == "__main__":
    main()
