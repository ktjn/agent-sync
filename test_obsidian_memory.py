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
        result = {tools: ['search_notes', 'list_directory', 'read_note', 'write_note', 'patch_note'].map(name =>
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
        const reply = args.oldString === 'stale' ? {success: false, message: 'No match'} :
            request.params.name === 'patch_note' ?
                {success: true, argv: process.argv.slice(2), call: request.params} :
                [process.argv.slice(2), request.params];
        const text = error ? 'missing note' : JSON.stringify(reply);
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
            ("list", "wiki", "list_directory", {"path": "wiki"}),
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

    def test_revision_requires_a_single_exact_match(self):
        self.configure()
        result = self.run_memory("revise", "wiki/Project.md", body=json.dumps({"old": "blå", "new": "grön"}))
        self.assertEqual(result.returncode, 0, result.stderr)
        reply = json.loads(result.stdout)
        self.assertEqual(reply["argv"], [str(self.root)])
        self.assertEqual(reply["call"], {"name": "patch_note", "arguments": {
            "path": "wiki/Project.md", "oldString": "blå", "newString": "grön", "replaceAll": False,
        }})
        stale = self.run_memory("revise", "wiki/Project.md", body=json.dumps({"old": "stale", "new": "grön"}))
        self.assertNotEqual(stale.returncode, 0)
        self.assertIn("No match", stale.stderr)
        self.assertEqual(stale.stdout, "")

    def test_mutations_reject_raw_sources_and_revisions_outside_wiki(self):
        self.configure()
        for action, path, body in [
            ("save", " raw/Article.md ", "change"),
            ("save", "Raw/Article.md", "change"),
            ("save", "wiki/../raw/Article.md", "change"),
            ("revise", "wiki/../Project.md", '{"old":"a","new":"b"}'),
            ("revise", "Project.md", '{"old":"a","new":"b"}'),
        ]:
            with self.subTest(path=path):
                result = self.run_memory(action, path, body=body)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("path", result.stderr)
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
