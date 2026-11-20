"""Build the Claude Desktop extension: dist/heretto-ccms-<version>.mcpb.

Run from anywhere: python desktop-extension/build.py
Needs uv and Node (for the mcpb packer). The bundle carries the server's source,
pyproject.toml and a uv.lock; Claude Desktop installs Python and the locked
dependencies on the user's machine.
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / "desktop-extension"
MCPB = "@anthropic-ai/mcpb@2.1.2"
# Copied into the bundle (README and LICENSE are needed to build the package).
FILES = ("pyproject.toml", "README.md", "LICENSE")


def version() -> str:
    for line in (ROOT / "src/heretto_ccms_mcp/__init__.py").read_text().splitlines():
        if line.startswith("__version__"):
            return line.split("=")[1].strip().strip("\"'")
    sys.exit("No __version__ in src/heretto_ccms_mcp/__init__.py")


def main() -> None:
    manifest = json.loads((HERE / "manifest.json").read_text())
    if manifest["version"] != version():
        sys.exit(
            f"manifest.json version {manifest['version']} doesn't match the "
            f"package version {version()}"
        )
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    output = dist / f"heretto-ccms-{version()}.mcpb"
    with tempfile.TemporaryDirectory() as stage:
        stage = Path(stage)
        for name in FILES:
            shutil.copy2(ROOT / name, stage / name)
        for name in ("manifest.json", ".mcpbignore"):
            shutil.copy2(HERE / name, stage / name)
        shutil.copytree(
            ROOT / "src",
            stage / "src",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        subprocess.run(["uv", "lock", "--quiet"], cwd=stage, check=True)
        subprocess.run(
            ["npx", "--yes", MCPB, "pack", str(stage), str(output)],
            check=True,
            shell=sys.platform == "win32",
        )
    print(output)


if __name__ == "__main__":
    main()
