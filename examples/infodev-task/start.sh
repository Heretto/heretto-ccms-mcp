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
#
# Settings, secrets and state live OUTSIDE the task folder, in
# ~/.heretto-ccms-mcp/tasks/<TICKET>/, and the session is told not to read or
# edit them: an agent misled by content it reads can't take the token, widen
# its own write scope, or forge the review gate's evidence.
set -e
cd "${0:A:h}"
TICKET=${TICKET:-${PWD:t}}
# Overrides, given on the command line (TASK_HOME=... ./start.sh), not
# exported: TASK_HOME (settings and state), MCP_REPO (this repository's
# checkout) and MCP_PYTHON (a Python with the server installed; by default the
# checkout's .venv, as the README installs it). They aren't HERETTO_* names:
# the server refuses HERETTO_* variables it doesn't know.
TASK_HOME=${TASK_HOME:-$HOME/.heretto-ccms-mcp/tasks/$TICKET}
REPO=${MCP_REPO:-$HOME/Development/heretto-ccms-mcp}
PY=${MCP_PYTHON:-$REPO/.venv/bin/python}
PLAYWRIGHT_MCP=@playwright/mcp@0.0.85  # pinned; update deliberately

[[ -x $PY ]] || { echo "No Python with the server at $PY (set MCP_PYTHON)."; exit 1; }
mkdir -p -m 700 "$TASK_HOME"
for f in heretto.env browser.env; do
  if [[ -f $f ]]; then
    echo "Moving $f to $TASK_HOME (settings stay outside the task folder)."
    mv -n "$f" "$TASK_HOME/$f" && chmod 600 "$TASK_HOME/$f"
  fi
done
[[ -f $TASK_HOME/heretto.env ]] || { echo "No settings: copy heretto.env.example to $TASK_HOME/heretto.env and fill it in."; exit 1; }
[[ -f $TASK_HOME/browser.env ]] || { echo "No browser sign-in: copy browser.env.example to $TASK_HOME/browser.env and fill it in."; exit 1; }
mkdir -p screenshots drafts "$TASK_HOME/state/playwright"

# Rebuild the browser's sign-in (a private, quoted dotenv file: unquoted #
# or $ cut values short in the first trial) and the session's MCP config.
"$PY" - "$TASK_HOME" "$PWD" "$PY" "$PLAYWRIGHT_MCP" <<'PYEOF'
import json, os, re, sys
home, task, py, playwright = sys.argv[1:5]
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
login = read(os.path.join(home, "browser.env"))
user, password = login.get("HERETTO_LOGIN_USER", ""), login.get("HERETTO_LOGIN_PASSWORD", "")
if not user or not password:
    sys.exit("browser.env needs HERETTO_LOGIN_USER and HERETTO_LOGIN_PASSWORD")
if "'" in user + password:
    sys.exit("A sign-in value contains a single quote, which dotenv can't quote safely")
def private(path, text):
    # Replace, never follow a link someone put there, and always 0600.
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
secrets = os.path.join(home, "browser-secrets.env")
private(secrets, f"HERETTO_LOGIN_USER='{user}'\nHERETTO_LOGIN_PASSWORD='{password}'\n")
config = {
    "mcpServers": {
        "heretto-ccms": {
            "command": py,
            "args": ["-m", "heretto_ccms_mcp"],
            "env": {"HERETTO_ENV_FILE": os.path.join(home, "heretto.env")},
        },
        "playwright": {
            "command": "npx",
            "args": ["-y", playwright, "--browser", "chrome", "--headless", "--isolated",
                     "--secrets", secrets,
                     "--output-dir", os.path.join(home, "state", "playwright")],
        },
    }
}
private(os.path.join(home, "mcp.json"), json.dumps(config, indent=2))
# The session may not read or change the task's settings and state.
os.makedirs(os.path.join(task, ".claude"), exist_ok=True)
# "//" marks an absolute path in Claude Code permission rules; a single "/"
# is relative to the settings file and would protect nothing (checked).
rules = [f"{tool}(/{home}/**)" for tool in ("Read", "Edit", "Write")]
with open(os.path.join(task, ".claude", "settings.json"), "w") as f:
    json.dump({"permissions": {"deny": rules}}, f, indent=2)
print(f"Browser signs in as {user} (password: {len(password)} characters)")
PYEOF

# Say who this session will be, before anything starts.
grep -E '^HERETTO_(BASE_URL|ACCOUNT|ACCESS|WRITE_PATHS|WRITE_BRANCHES|AGENT_ID|STATE_DIR)=' "$TASK_HOME/heretto.env" | sed 's/^/  /'

export HERETTO_ENV_FILE="$TASK_HOME/heretto.env"
export DITA_PLUGIN_PYTHON="$PY"
exec claude --strict-mcp-config --mcp-config "$TASK_HOME/mcp.json" \
  --plugin-dir "$REPO/dita-plugin" "$@"
