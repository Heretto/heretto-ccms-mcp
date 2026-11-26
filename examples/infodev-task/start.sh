#!/bin/zsh
# Start an agent session for one infodev task, from the task folder.
#
# The session gets exactly two tool servers, both defined here:
#   heretto-ccms  this task's settings (heretto.env): its account and where it
#                 may change content
#   playwright    a headless browser of its own, for trying features and
#                 taking screenshots; it signs in with browser.env
# --strict-mcp-config keeps every other server out (your everyday
# heretto-ccms, the plugin's copy). The DITA plugin adds its skills, the
# reviewer agent and its hooks.
set -e
cd "${0:A:h}"
REPO=${HERETTO_MCP_REPO:-$HOME/Development/heretto-ccms-mcp}
PY=${HERETTO_MCP_PYTHON:-$HOME/.heretto-ccms-mcp/venv/bin/python}
PLAYWRIGHT_MCP=@playwright/mcp@0.0.85  # pinned; update deliberately

[[ -f heretto.env ]] || { echo "No heretto.env here: copy heretto.env.example and fill it in."; exit 1; }
[[ -x $PY ]] || { echo "No Python with the server at $PY (set HERETTO_MCP_PYTHON)."; exit 1; }

# The browser's sign-in, rebuilt on every start as a private, quoted dotenv
# file: unquoted values with # or $ are cut short by dotenv parsers (this
# cost 3 failed sign-ins in the first trial). From browser.env if present,
# else the account and API token in heretto.env.
"$PY" - <<'PYEOF'
import os, re, sys
def read(path):
    values = {}
    for line in open(path):
        m = re.match(r"^\s*([A-Z_]+)\s*=\s*(.*?)\s*$", line)
        if m and not line.lstrip().startswith("#"):
            v = m.group(2)
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                v = v[1:-1]
            values[m.group(1)] = v
    return values
env = read("heretto.env")
login = read("browser.env") if os.path.exists("browser.env") else {}
user = login.get("HERETTO_LOGIN_USER") or env.get("HERETTO_ACCOUNT", "")
password = login.get("HERETTO_LOGIN_PASSWORD") or env.get("HERETTO_API_TOKEN", "")
if not user or not password:
    sys.exit("No browser sign-in: add browser.env (HERETTO_LOGIN_USER, HERETTO_LOGIN_PASSWORD)")
if "'" in user + password:
    sys.exit("A sign-in value contains a single quote, which dotenv can't quote safely")
fd = os.open(".browser-secrets.env", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    f.write(f"HERETTO_LOGIN_USER='{user}'\nHERETTO_LOGIN_PASSWORD='{password}'\n")
print(f"Browser signs in as {user} (password: {len(password)} characters)")
PYEOF

mkdir -p state/playwright screenshots
cat > mcp.json <<JSON
{
  "mcpServers": {
    "heretto-ccms": {
      "command": "$PY",
      "args": ["-m", "heretto_ccms_mcp"],
      "env": {"HERETTO_ENV_FILE": "$PWD/heretto.env"}
    },
    "playwright": {
      "command": "npx",
      "args": ["-y", "$PLAYWRIGHT_MCP", "--browser", "chrome", "--headless", "--isolated",
               "--secrets", "$PWD/.browser-secrets.env",
               "--output-dir", "$PWD/state/playwright"]
    }
  }
}
JSON

# Say who this session will be, before anything starts.
grep -E '^HERETTO_(BASE_URL|ACCOUNT|ACCESS|WRITE_PATHS|WRITE_BRANCHES|AGENT_ID)=' heretto.env | sed 's/^/  /'

export HERETTO_ENV_FILE="$PWD/heretto.env"
export DITA_PLUGIN_PYTHON="$PY"
exec claude --strict-mcp-config --mcp-config "$PWD/mcp.json" \
  --plugin-dir "$REPO/dita-plugin" "$@"
