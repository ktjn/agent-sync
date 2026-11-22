import json
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class SyncReportTest(unittest.TestCase):
    def test_sync_reports_pull_and_link_outcomes(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copyfile(Path(__file__).with_name("agent_sync.py"), root / "agent_sync.py")
            upstream = root / "upstream"
            master = root / "master"
            target = root / "agent"

            def git(*args):
                result = subprocess.run(
                    ["git", "-C", str(upstream), *args], check=True, capture_output=True, text=True,
                )
                return result.stdout.strip()

            def write(path, content):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")

            write(upstream / "SKILL.md", "New skill")
            write(upstream / "skills" / "changed" / "SKILL.md", "Updated skill")
            write(upstream / "skills" / "same" / "SKILL.md", "Same skill")
            git("init")
            git("add", ".")
            tree = git("write-tree")
            commit = git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                         "commit-tree", tree, "-m", "Add fixture skills")
            git("update-ref", "HEAD", commit)

            write(master / "AGENTS.md", "Shared instructions")
            write(master / "skills" / "changed" / "SKILL.md", "Old skill")
            write(master / "skills" / "same" / "SKILL.md", "Same skill")
            write(target / "conflict.md", "Local instructions")
            write(target / "skills" / "same" / "SKILL.md", "Local skill")

            config = {
                "sources": [
                    {"name": "new", "url": upstream.as_uri()},
                    {"name": "existing", "url": upstream.as_uri(), "mode": "multi", "subdir": "skills"},
                    {"name": "missing", "url": upstream.as_uri(), "subdir": "missing"},
                ],
                "agents": {
                    "linked": {
                        "instructions": {"path": str(target / "AGENTS.md"), "master": "AGENTS.md"},
                        "skills_dir": str(target / "skills"),
                    },
                    "conflict": {"instructions": {"path": str(target / "conflict.md"), "master": "AGENTS.md"}},
                    "missing": {"instructions": {"path": str(target / "missing.md"), "master": "missing.md"}},
                },
            }
            write(root / "config.yaml", json.dumps(config))

            result = subprocess.run(
                ["uv", "run", str(root / "agent_sync.py"), "sync"],
                cwd=root, capture_output=True, text=True, encoding="utf-8",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((target / "conflict.md").read_text(encoding="utf-8"), "Local instructions")
            self.assertEqual((target / "skills" / "same" / "SKILL.md").read_text(encoding="utf-8"), "Local skill")
            self.assertTrue(result.stdout.rstrip().endswith(
                "Sync summary\n"
                "  Pull | Sources checked: 3 | Skills: 1 new, 1 updated, 1 unchanged | Missing source paths: 1\n"
                "  Link | Agents processed: 3 | Instructions applied: 1 | Skills applied: 2 | "
                "Conflicts: 1 | Missing master instructions: 1 | Local skills kept: 1"
            ), result.stdout)


if __name__ == "__main__":
    unittest.main()
