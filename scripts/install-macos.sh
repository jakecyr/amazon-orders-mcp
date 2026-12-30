#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
root="$HOME/.local/share/amazon-orders-mcp"
bin="$HOME/.local/bin/amazon-orders-mcp"
label=local.amazon-orders-mcp.sync
plist="$HOME/Library/LaunchAgents/$label.plist"
mkdir -p "$root" "$(dirname "$bin")" "$(dirname "$plist")"
if [[ -e "$bin" && "$(readlink "$bin" || true)" != "$root/runtime/bin/amazon-orders-mcp" ]]; then
    echo "Existing executable at $bin. Resolve it before installing." >&2
    exit 1
fi
UV_PROJECT_ENVIRONMENT="$root/runtime" uv sync --reinstall-package amazon-orders-mcp --locked --no-dev --no-editable --python 3.12
"$root/runtime/bin/playwright" install chromium --no-shell
ln -sfn "$root/runtime/bin/amazon-orders-mcp" "$bin"
"$root/runtime/bin/python" - "$label" "$bin" "$plist" <<'PY'
import plistlib
import sys

_, label, executable, plist = sys.argv
with open(plist, "wb") as output:
    plistlib.dump(dict(Label=label, ProgramArguments=[executable, "scheduled-sync"],
                        RunAtLoad=True, StartInterval=21600, ProcessType="Background",
                        StandardOutPath="/dev/null", StandardErrorPath="/dev/null"), output)
PY
plutil -lint "$plist"
domain="gui/$(id -u)"
launchctl bootout "$domain/$label" 2>/dev/null || true
launchctl bootstrap "$domain" "$plist"
"$bin" status
