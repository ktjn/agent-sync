# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp==1.30.0", "filelock>=3.18,<5"]
# ///
import argparse
import asyncio
import json
import sys
from contextlib import nullcontext
from datetime import timedelta
from pathlib import Path

from filelock import FileLock
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def configuration():
    path = Path.home() / ".agent-sync" / "obsidian-memory.json"
    config = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(config, dict) or not all(isinstance(config.get(key), str) for key in ("root", "server")):
        raise ValueError(f"Expected root and server paths in {path}")
    root = Path(config["root"])
    server = Path(config["server"])
    if not root.is_absolute() or not root.is_dir():
        raise ValueError(f"Expected an existing absolute root directory in {path}")
    if not server.is_absolute() or not server.is_file():
        raise ValueError(f"Expected an existing absolute server file in {path}")
    return root, server


async def call(server, root, read_only, tool, arguments):
    argv = [str(server), str(root)]
    if read_only:
        argv.append("--read-only")
    async with stdio_client(StdioServerParameters(command="node", args=argv)) as streams:
        async with ClientSession(*streams, read_timeout_seconds=timedelta(seconds=30)) as session:
            await session.initialize()
            return await session.call_tool(tool, arguments)


def main():
    parser = argparse.ArgumentParser(description="Access shared Obsidian memory through MCPVault.")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("search").add_argument("query")
    commands.add_parser("read").add_argument("path")
    commands.add_parser("save", help="Append Markdown from standard input").add_argument("path")
    args = parser.parse_args()
    root, server = configuration()
    if args.action == "search":
        tool, arguments = "search_notes", {"query": args.query, "limit": 5}
    elif args.action == "read":
        tool, arguments = "read_note", {"path": args.path}
    else:
        content = sys.stdin.read()
        if not content.strip():
            raise ValueError("Provide Markdown on standard input.")
        tool, arguments = "write_note", {"path": args.path, "mode": "append", "content": content}

    read_only = args.action != "save"
    lock = nullcontext() if read_only else FileLock(Path.home() / ".agent-sync" / "obsidian-memory.lock", timeout=60)
    with lock:
        result = asyncio.run(call(server, root, read_only, tool, arguments))
    for block in result.content:
        if block.type == "text":
            print(block.text, file=sys.stderr if result.isError else sys.stdout)
    return int(bool(result.isError))


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(str(error))
