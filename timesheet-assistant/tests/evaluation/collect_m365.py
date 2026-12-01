#!/usr/bin/env python3
"""Call one Microsoft 365 MCP tool through a read-only local server."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

SERVER_PACKAGE = "@softeria/ms-365-mcp-server@0.128.2"
DEFAULT_PRESET = "mail,calendar,work"


def normalize_call_result(raw: dict[str, Any]) -> Any:
    """Parse a successful single-text JSON result; preserve other shapes."""
    if raw.get("isError") or raw.get("is_error"):
        messages = [
            str(item.get("text", ""))
            for item in raw.get("content", [])
            if isinstance(item, dict)
        ]
        raise RuntimeError("; ".join(messages) or "Microsoft 365 MCP call failed")

    content = raw.get("content", [])
    if len(content) == 1 and isinstance(content[0], dict):
        text = content[0].get("text")
        if isinstance(text, str):
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                pass
    return raw


async def call_tool(tool_name: str, arguments: dict[str, Any], preset: str) -> Any:
    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
    except ImportError as exc:
        raise RuntimeError(
            "The mcp Python package is required. Run with the Hermes venv Python."
        ) from exc

    params = StdioServerParameters(
        command="npx",
        args=[
            "-y",
            SERVER_PACKAGE,
            "--read-only",
            "--org-mode",
            "--preset",
            preset,
        ],
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            available = {tool.name for tool in (await session.list_tools()).tools}
            if tool_name not in available:
                raise ValueError(
                    f"Unknown tool {tool_name!r}; use --list-tools to inspect the server"
                )
            result = await session.call_tool(tool_name, arguments)
            raw = result.model_dump(mode="json", by_alias=True)
            return normalize_call_result(raw)


async def list_tools(preset: str) -> list[dict[str, Any]]:
    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
    except ImportError as exc:
        raise RuntimeError(
            "The mcp Python package is required. Run with the Hermes venv Python."
        ) from exc

    params = StdioServerParameters(
        command="npx",
        args=[
            "-y",
            SERVER_PACKAGE,
            "--read-only",
            "--org-mode",
            "--preset",
            preset,
        ],
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            return [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "input_schema": tool.input_schema,
                }
                for tool in (await session.list_tools()).tools
            ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tool", help="MCP tool name")
    parser.add_argument("--args", default="{}", help="Tool arguments as JSON")
    parser.add_argument("--output", required=True, help="Output JSON path")
    parser.add_argument("--preset", default=DEFAULT_PRESET)
    parser.add_argument("--list-tools", action="store_true")
    args = parser.parse_args()

    if not args.list_tools and not args.tool:
        parser.error("--tool is required unless --list-tools is used")
    arguments = json.loads(args.args)
    if not isinstance(arguments, dict):
        parser.error("--args must decode to a JSON object")

    if args.list_tools:
        result = asyncio.run(list_tools(args.preset))
    else:
        result = asyncio.run(call_tool(args.tool, arguments, args.preset))

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
