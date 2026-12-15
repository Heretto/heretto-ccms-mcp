"""Main entry point for the Heretto CCMS MCP server."""

import asyncio
import sys


def run() -> None:
    """Console-script entry point: the server, or a keychain command."""
    from .keychain import COMMANDS

    if sys.argv[1:2] and sys.argv[1] in COMMANDS:
        from .keychain import main as keychain

        sys.exit(keychain(sys.argv[1:]))
    if sys.argv[1:2] == ["serve"]:
        from .hosted import serve

        sys.exit(serve(sys.argv[2:]))
    if sys.argv[1:2] == ["configure"]:
        from .settings_app import main as configure

        sys.exit(configure(sys.argv[2:]))
    from .server import main

    asyncio.run(main())


if __name__ == "__main__":
    run()
