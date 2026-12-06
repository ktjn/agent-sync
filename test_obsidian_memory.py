import json
import os
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

SCRIPT = Path(__file__).parent / "master" / "skills" / "obsidian-memory" / "memory.py"
SERVER = """
const fs = require('node:fs');
const path = require('node:path');
const readline = require('node:readline');
readline.createInterface({input: process.stdin}).on('line', async line => {
    const request = JSON.parse(line);
    if (request.id === undefined) return;
    let result;
    if (request.method === 'initialize') {
        result = {protocolVersion: request.params.protocolVersion, capabilities: {tools: {}},
                  serverInfo: {name: 'fixture', version: '1'}};
    } else if (request.method === 'tools/list') {
        result = {tools: ['search_notes', 'read_note', 'write_note'].map(name =>
            ({name, inputSchema: {type: 'object'}}))};
    } else if (request.method === 'tools/call') {
        const args = request.params.arguments;
        if (request.params.name === 'write_note' && args.path === 'shared.md') {
            const note = path.join(process.argv[2], args.path);
            const before = fs.readFileSync(note, 'utf8');
            await new Promise(resolve => setTimeout(resolve, 750));
            fs.writeFileSync(note, before + args.content);
        }
        const error = request.params.arguments.path === 'missing.md';
        const text = error ? 'missing note' : JSON.stringify([process.argv.slice(2), request.params]);
        result = {content: [{type: 'text', text}], isError: error};
    } else {
        throw Error(request.method);
    }
    console.log(JSON.stringify({jsonrpc: '2.0', id: request.id, result}));
});
"""


class ObsidianMemoryTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home / "Agent Memory"

    def configure(self):
        self.root.mkdir()
        server = self.home / "fixture.cjs"
        server.write_text(SERVER, encoding="utf-8")
        settings = self.home / ".agent-sync" / "obsidian-memory.json"
        settings.parent.mkdir()
        settings.write_text(json.dumps({"root": str(self.root), "server": str(server)}), encoding="utf-8")

    def run_memory(self, *args, body=""):
        return subprocess.run(
            ["uv", "run", "--script", str(SCRIPT), *args],
            env={**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home)},
            input=body, capture_output=True, encoding="utf-8", check=False, timeout=90,
        )

    def test_missing_configuration_fails_without_using_working_directory(self):
        result = self.run_memory("search", "preferences")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("obsidian-memory.json", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_scoped_search_read_and_append(self):
        self.configure()
        for action, target, tool, arguments in [
            ("search", "preferences", "search_notes", {"query": "preferences", "limit": 5}),
            ("read", "Project.md", "read_note", {"path": "Project.md"}),
            ("save", "Project.md", "write_note", {"path": "Project.md", "mode": "append", "content": "blå\n"}),
        ]:
            with self.subTest(action=action):
                result = self.run_memory(action, target, body="blå\n")
                self.assertEqual(result.returncode, 0, result.stderr)
                argv, call = json.loads(result.stdout)
                self.assertEqual(argv, [str(self.root)] + ([] if action == "save" else ["--read-only"]))
                self.assertEqual(call, {"name": tool, "arguments": arguments})

    def test_tool_error_returns_nonzero(self):
        self.configure()
        result = self.run_memory("read", "missing.md")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing note", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_simultaneous_saves_preserve_both_entries(self):
        self.configure()
        note = self.root / "shared.md"
        note.write_text("original\n", encoding="utf-8")
        with ThreadPoolExecutor(max_workers=2) as pool:
            saves = [pool.submit(self.run_memory, "save", "shared.md", body=entry) for entry in ("one\n", "two\n")]
            for save in saves:
                result = save.result()
                self.assertEqual(result.returncode, 0, result.stderr)
        self.assertCountEqual(note.read_text(encoding="utf-8").splitlines(), ["original", "one", "two"])
