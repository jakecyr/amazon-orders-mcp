# Amazon Orders MCP

Query your own Amazon.com orders from a local SQLite database. Import a date range from an Amazon retail export or refresh it using an existing browser session. The server speaks MCP over standard input and output. It opens no listening port.

## Install on macOS

Install [uv](https://docs.astral.sh/uv/) and the Codex CLI. From the repository root, run the following commands.

```sh
./scripts/install-macos.sh
codex plugin marketplace add "$PWD"
codex plugin add amazon-orders@local-order-tools
```

Open a fresh local thread in Codex or a compatible ChatGPT desktop installation using the same plugin configuration. Ask for the order sync status. The server runs on demand. To use a different MCP client, configure the absolute path of `~/.local/bin/amazon-orders-mcp` as the executable and `serve` as the argument.

The installer uses a locked Python environment outside the checkout, installs Chromium for sign-in and creates a per-user launch agent. At login and every six hours while logged in, the agent checks for a saved session and refreshes the most recent seven calendar days. With no session or a paused session it does nothing. Rerun the installer after updating the code.

## Import a range

Dates include both endpoints. Timestamps with time zones are converted to the Mac's local calendar. Choose either source or use both for the same account.

**Historical export.** Download the retail order history from Amazon. Pass a CSV or a ZIP containing Retail.OrderHistory CSV files. The CLI reads the source in place.

```sh
~/.local/bin/amazon-orders-mcp import ~/Downloads/history.zip --start 2024-01-01 --end 2024-12-31
```

For on-demand imports through MCP, stage a retail ZIP in the private directory. Remove the staged ZIP after importing if you no longer need it. The tool cannot select arbitrary file paths.

```sh
install -m 600 ~/Downloads/history.zip ~/.local/share/amazon-orders-mcp/history.zip
```

Ask the plugin to “Import orders from the staged export for January 1 through January 31, 2024.” This calls `sync_orders` with the following arguments.

```json
{"source":"export","start":"2024-01-01","end":"2024-01-31"}
```

**Live Amazon.com.** Sign in directly in the separate browser window. The first login refreshes the last seven days. A manual sync accepts up to 366 days per call. For large ranges use an export or the CLI to avoid client timeouts.

```sh
~/.local/bin/amazon-orders-mcp login
~/.local/bin/amazon-orders-mcp sync --start 2024-01-01 --end 2024-01-31
~/.local/bin/amazon-orders-mcp status
```

The unofficial [amazon-orders](https://pypi.org/project/amazon-orders/) client reads history pages newest first by year, so it may need to fetch pages newer than the requested range. Only matching dates are saved. Check Amazon's terms before enabling automated access. A sign-in challenge, access error or unexpected page pauses live reads until you sign in again. Do not try to bypass an access restriction. Local queries and export imports still work.

## Tools and data quality

| Tool | Result |
| --- | --- |
| search_orders | Product, ASIN, category or order ID matches with optional dates, limit and offset |
| get_order | One saved order and its items |
| get_spending | Gross purchases and known refunds grouped by month, category or total, separated by currency |
| get_refunds | Known return or refund signals by order date |
| get_sync_status | Order count, earliest and latest dates, session presence, pause reason and last successful import per source |
| sync_orders | Refresh a range from Amazon or the staged export. Only the local cache changes. |

Use one account per installation. Reimporting a range replaces matching orders by ID. Existing export details take priority over less detailed live history cards. Orders missing from a refresh remain in the cache. Earliest and latest dates do not guarantee complete coverage.

The retail importer expects UTF-8 headers including Order ID, Order Date, Currency, Product Name and Total Owed. It sums Total Owed per non-cancelled line. Check a sample against the original export before relying on spending totals. Amounts assume two decimal places. Live history assumes USD. Missing totals are counted separately. Missing item prices are unknown. Orders with multiple categories are grouped under Mixed. Missing categories appear as Uncategorized.

Refunds are partial. The importer uses return status and optional Refund Amount fields. Live sync looks for return or refund signals and requests details for those orders. Separate return reports are not parsed. Older returns can fall outside the scheduled refresh window.

## Privacy and optional remote access

The database and Amazon session live under `~/.local/share/amazon-orders-mcp` with owner-only permissions. They are not encrypted by the application. Protect the account, disk and backups. Treat the session like a password. Only sign in through the Amazon window. The service does not save your password. It omits address, payment, tracking, gift and recipient fields. Product names and order IDs may still be sensitive. Results requested by a connected client are shared with that client and may enter its model context.

For access outside the desktop, follow [OpenAI Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels). Install the official tunnel-client, create a dedicated private tunnel and a runtime key restricted to Tunnels Read and Use. Use only a personal scope where you alone can invoke the tunnel. The local server has no separate per-user authentication.

```sh
python3 scripts/connect-tunnel.py
```

Enter the key at the hidden terminal prompt only. The helper stores it in a private file and starts a managed stdio tunnel. Check readiness with `tunnel-client runtimes status amazon-orders` and add the tunnel as a private custom MCP server in ChatGPT. Never publish the connection, share it with a workspace or expose the server through a public URL. Remove or revoke the tunnel separately when done.

## Development and removal

```sh
uv sync --locked
uv run pytest -q
uv run ruff check orders_mcp scripts tests
```

Tests use synthetic purchases and temporary storage. Remove the local integration with the following commands. These preserve your database, session and installed runtime. Revoke any remote access before removing local data.

```sh
launchctl bootout "gui/$(id -u)/local.amazon-orders-mcp.sync"
rm "$HOME/Library/LaunchAgents/local.amazon-orders-mcp.sync.plist"
codex plugin remove amazon-orders@local-order-tools
codex plugin marketplace remove local-order-tools
```
