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


def writable_path(root, value, revise):
    root = root.resolve()
    relative = Path(value.strip().replace("\\", "/"))
    if not relative.parts or relative.anchor or ".." in relative.parts:
        raise ValueError("Provide a relative note path without parent traversal.")
    if sys.platform == "win32" and any(":" in part or part.endswith((".", " ")) for part in relative.parts):
        raise ValueError("Provide a canonical Windows note path.")
    target = (root / relative).resolve()
    if not target.is_relative_to(root):
        raise ValueError("Provide a note path within Agent Memory.")
    target_relative = target.relative_to(root)
    if any(path.parts and path.parts[0].casefold() == "raw" for path in (relative, target_relative)):
        raise ValueError("The raw source path is read-only.")
    if target.is_relative_to((root / "raw").resolve()):
        raise ValueError("The raw source path is read-only.")
    wiki = root / "wiki"
    if revise and (relative.suffix != ".md" or not relative.is_relative_to("wiki")
                   or wiki.resolve() != wiki or not target.is_relative_to(wiki)):
        raise ValueError("Provide a Markdown note path inside the wiki directory.")
    return relative.as_posix()


def patch_arguments(path):
    patch = json.load(sys.stdin)
    if (not isinstance(patch, dict) or not isinstance(patch.get("old"), str) or not patch["old"]
            or not isinstance(patch.get("new"), str)):
        raise ValueError('Provide a JSON object with nonempty "old" text and "new" replacement text.')
    return {"path": path, "oldString": patch["old"], "newString": patch["new"], "replaceAll": False}


def patch_succeeded(result, messages):
    try:
        response = result.structuredContent or json.loads(messages[0])
    except (IndexError, ValueError):
        return False
    return isinstance(response, dict) and response.get("success") is True


def main():
    parser = argparse.ArgumentParser(description="Access shared Obsidian memory through MCPVault.")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("search").add_argument("query")
    commands.add_parser("list").add_argument("path")
    commands.add_parser("read").add_argument("path")
    commands.add_parser("save", help="Append Markdown from standard input").add_argument("path")
    commands.add_parser("revise", help="Replace one exact match in a wiki note using JSON on standard input").add_argument("path")
    args = parser.parse_args()
    root, server = configuration()
    if args.action == "search":
        tool, arguments = "search_notes", {"query": args.query, "limit": 5}
    elif args.action == "list":
        tool, arguments = "list_directory", {"path": args.path}
    elif args.action == "read":
        tool, arguments = "read_note", {"path": args.path}
    elif args.action == "save":
        content = sys.stdin.read()
        if not content.strip():
            raise ValueError("Provide Markdown on standard input.")
        tool, arguments = "write_note", {"path": writable_path(root, args.path, False), "mode": "append", "content": content}
    else:
        tool, arguments = "patch_note", patch_arguments(writable_path(root, args.path, True))

    read_only = args.action in {"search", "list", "read"}
    lock = nullcontext() if read_only else FileLock(Path.home() / ".agent-sync" / "obsidian-memory.lock", timeout=60)
    with lock:
        result = asyncio.run(call(server, root, read_only, tool, arguments))
    messages = [block.text for block in result.content if block.type == "text"]
    failed = bool(result.isError) or (args.action == "revise" and not patch_succeeded(result, messages))
    for message in messages or (["MCPVault did not confirm the requested operation."] if failed else []):
        print(message, file=sys.stderr if failed else sys.stdout)
    return int(failed)


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(str(error))
