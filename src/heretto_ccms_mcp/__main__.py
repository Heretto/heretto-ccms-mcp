"""Main entry point for the Heretto CCMS MCP server."""

import asyncio

from .server import main


def run() -> None:
    """Console-script entry point."""
    asyncio.run(main())


if __name__ == "__main__":
    run()
