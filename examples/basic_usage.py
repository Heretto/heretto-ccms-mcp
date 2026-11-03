#!/usr/bin/env python3
"""Example usage of Heretto CCMS MCP tools."""

import asyncio

from heretto_ccms_mcp.client import HerettoCCMSClient
from heretto_ccms_mcp.config import get_settings


async def main():
    """Demonstrate basic usage of the Heretto CCMS client."""
    # Load settings from environment
    settings = get_settings()
    client = HerettoCCMSClient(settings)

    print(f"Connected to Heretto CCMS: {settings.heretto_org}")

    # Example 1: Search for content
    print("\n1. Searching for 'installation' topics...")
    try:
        results = await client.search(
            query="installation", search_type="FILES_ONLY", end_offset=5
        )
        print(f"Found {results.get('totalCount', 0)} results")
        for result in results.get("results", [])[:3]:
            print(f"  - {result.get('name')} ({result.get('id')})")
    except Exception as e:
        print(f"Search error: {e}")

    # Example 2: Get branches
    print("\n2. Getting branches...")
    try:
        branches = await client.get_branches()
        print(f"Found {len(branches)} branches")
        for branch in branches[:3]:
            print(f"  - {branch.get('name', 'unnamed')}")
    except Exception as e:
        print(f"Branch error: {e}")

    # Example 3: Get document info (if you have a known UUID)
    # document_id = "your-document-uuid-here"
    # print(f"\n3. Getting document info for {document_id}...")
    # try:
    #     doc_info = await client.get_document_info(document_id)
    #     print(f"Document: {doc_info.get('name', {}).get('_text', 'Unknown')}")
    #     print(f"Owner: {doc_info.get('owner', {}).get('_text', 'Unknown')}")
    #     print(f"Last modified: {doc_info.get('last-modified', 'Unknown')}")
    # except Exception as e:
    #     print(f"Document error: {e}")


if __name__ == "__main__":
    asyncio.run(main())
