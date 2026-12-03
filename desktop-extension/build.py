"""Build the Claude Desktop extension: dist/heretto-ccms-<version>.mcpb.

Run from anywhere: python desktop-extension/build.py

For one setup rolled out to everyone, build it with a profile:

    python desktop-extension/build.py --profile acme.toml [--name "..."] [--version 1.0.1]

gives dist/heretto-ccms-<slug>-<version>.mcpb with the profile bundled and
always selected; its form asks only for the organization, account and token
and what the profile needs (a folder or branch), and its name and description
come from the profile.
Needs uv and Node (for the mcpb packer). The bundle carries the server's source,
pyproject.toml and a uv.lock; Claude Desktop installs Python and the locked
dependencies on the user's machine.
"""

import argparse
import copy
import json
import re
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


# Plain versions only: a pre-release (1.0.0-acme.1) sorts below 1.0.0.
SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def build_version(given, package: str) -> str:
    """The extension's version: the package's, or one given for this build.
    Claude Desktop doesn't replace an installed extension with one of the
    same version, so each build handed out needs a new one; the MCP server's
    own version stays the release's. Never lower than the release."""
    if given is None:
        return package
    found, base = SEMVER.match(given), SEMVER.match(package)
    if not found:
        sys.exit(f"--version {given!r} isn't a plain version like 1.0.3")
    if base and tuple(map(int, found.groups())) < tuple(map(int, base.groups())):
        sys.exit(f"--version {given} is lower than the MCP server's {package}")
    return given


PROFILE_FILE = "profile.toml"
# Form fields for settings the profile may set itself.
FIELD_SETTINGS = {"org": "org", "base_url": "base_url"}
NEEDED_FIELDS = {
    "write_paths": {
        "title": "Folders Claude may change",
        "description": (
            "Required by this setup. The folders Claude may change, such as "
            "branch/repository/documents/folder; separate several with commas. "
            "Add a level for other people's content if your administrator says "
            "so, for example branch/docs/guides:suggest. "
            "Ask your administrator if you don't know them."
        ),
    },
    "write_branches": {
        "title": "Branch Claude may change",
        "description": (
            "Required by this setup. The branch Claude may change, such as dev, "
            "or with a level for other people's content, such as dev:suggest. "
            "Ask your administrator if you don't know it."
        ),
    },
}


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "profile"


def load_profile(path: Path):
    """The profile, validated as the server validates it."""
    sys.path.insert(0, str(ROOT / "src"))
    from heretto_ccms_mcp.profile import read_profile

    return read_profile(path)


def profile_manifest(manifest: dict, profile, display_name=None) -> dict:
    """The extension's manifest for a build with ``profile`` bundled and
    selected."""
    m = copy.deepcopy(manifest)
    m["name"] = f"{manifest['name']}-{slug(profile.name)}"
    m["display_name"] = display_name or f"{manifest['display_name']} ({profile.name})"
    if profile.description:
        m["description"] = profile.description
    rest = manifest["long_description"].split("\n\n", 1)[1:]
    m["long_description"] = "\n\n".join(
        [
            f"Set up as {profile.name!r}"
            + (f": {profile.description}" if profile.description else "."),
            *rest,
        ]
    )
    env = m["server"]["mcp_config"]["env"]
    form = m["user_config"]
    drop = {f for f, key in FIELD_SETTINGS.items() if key in profile.settings}
    for field in ("write_paths", "write_branches"):
        if field in profile.needs:
            form[field] = {
                "type": "string",
                **NEEDED_FIELDS[field],
                "required": True,
            }
            env[f"HERETTO_{field.upper()}"] = "${user_config." + field + "}"
        else:
            drop.add(field)
    for field in drop:
        form.pop(field, None)
    for name, value in list(env.items()):
        used = re.findall(r"\$\{user_config\.(\w+)\}", value)
        if used and used[0] in drop:
            del env[name]
    env["HERETTO_PROFILE"] = "${__dirname}/" + PROFILE_FILE
    env["DESKTOP_ALLOW_CHANGES"] = "true"  # the profile decides
    return m


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", type=Path, help="a profile (.toml) to bundle")
    parser.add_argument("--name", help="the extension's name (with --profile)")
    parser.add_argument(
        "--version",
        help="the extension's version for this build (default: the MCP server's)",
    )
    args = parser.parse_args(argv)
    if args.name and not args.profile:
        parser.error("--name needs --profile")
    manifest = json.loads((HERE / "manifest.json").read_text())
    if manifest["version"] != version():
        sys.exit(
            f"manifest.json version {manifest['version']} doesn't match the "
            f"package version {version()}"
        )
    release = build_version(args.version, version())
    manifest["version"] = release
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    output = dist / f"heretto-ccms-{release}.mcpb"
    profile = None
    if args.profile:
        profile = load_profile(args.profile.resolve())
        manifest = profile_manifest(manifest, profile, args.name)
        output = dist / f"heretto-ccms-{slug(profile.name)}-{release}.mcpb"
    with tempfile.TemporaryDirectory() as stage:
        stage = Path(stage)
        for name in FILES:
            shutil.copy2(ROOT / name, stage / name)
        for name in ("manifest.json", ".mcpbignore"):
            shutil.copy2(HERE / name, stage / name)
        if profile or args.version:
            (stage / "manifest.json").write_text(json.dumps(manifest, indent=2))
        if profile:
            shutil.copy2(args.profile, stage / PROFILE_FILE)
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
