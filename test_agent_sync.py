import argparse
import io
import json
import os
import shutil
import subprocess
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import yaml

import agent_sync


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
                check=False,
                cwd=root,
                capture_output=True,
                text=True,
                encoding="utf-8",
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


class LinkFallbackTest(unittest.TestCase):
    def test_dir_fallback_order_symlink_junction_copy(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            src = root / "src_dir"
            src.mkdir()
            (src / "SKILL.md").write_text("skill", encoding="utf-8")

            with mock.patch.object(Path, "symlink_to", side_effect=OSError("no privilege")), \
                 mock.patch.object(agent_sync, "IS_WINDOWS", True), \
                 mock.patch.object(agent_sync, "make_junction", return_value=True) as m_junc:
                mode = agent_sync.link_one(src, root / "dst_junc")
                self.assertEqual(mode, "junction")
                m_junc.assert_called_once()

            with mock.patch.object(Path, "symlink_to", side_effect=OSError("no privilege")), \
                 mock.patch.object(agent_sync, "IS_WINDOWS", True), \
                 mock.patch.object(agent_sync, "make_junction", return_value=False):
                dst_copy = root / "dst_copy"
                mode = agent_sync.link_one(src, dst_copy)
                self.assertEqual(mode, "copy")
                self.assertEqual((dst_copy / "SKILL.md").read_text(encoding="utf-8"), "skill")

    def test_file_fallback_order_symlink_hardlink_copy(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            src = root / "AGENTS.md"
            src.write_text("rules", encoding="utf-8")

            with mock.patch.object(Path, "symlink_to", side_effect=OSError("no privilege")), \
                 mock.patch.object(agent_sync, "IS_WINDOWS", True), \
                 mock.patch.object(os, "link") as m_link:
                mode = agent_sync.link_one(src, root / "dst_hl")
                self.assertEqual(mode, "hardlink")
                m_link.assert_called_once()

            with mock.patch.object(Path, "symlink_to", side_effect=OSError("no privilege")), \
                 mock.patch.object(agent_sync, "IS_WINDOWS", True), \
                 mock.patch.object(os, "link", side_effect=OSError("cross-device")):
                dst_copy = root / "dst_copy.md"
                mode = agent_sync.link_one(src, dst_copy)
                self.assertEqual(mode, "copy")
                self.assertEqual(dst_copy.read_text(encoding="utf-8"), "rules")


class LinkBehaviorTest(unittest.TestCase):
    def _setup_workspace(self, root: Path):
        master = root / "master"
        master.mkdir(parents=True)
        (master / "AGENTS.md").write_text("master rules", encoding="utf-8")
        (master / "skills" / "managed").mkdir(parents=True)
        (master / "skills" / "managed" / "SKILL.md").write_text("managed v2", encoding="utf-8")
        (master / "skills" / "local_only").mkdir(parents=True)
        (master / "skills" / "local_only" / "SKILL.md").write_text("master copy", encoding="utf-8")

        target = root / "agent"
        target.mkdir()
        (target / "AGENTS.md").write_text("diverged local", encoding="utf-8")
        (target / "skills" / "local_only").mkdir(parents=True)
        (target / "skills" / "local_only" / "SKILL.md").write_text("agent local", encoding="utf-8")

        cfg = {
            "agents": {
                "a": {
                    "instructions": {"path": str(target / "AGENTS.md"), "master": "AGENTS.md"},
                    "skills_dir": str(target / "skills"),
                }
            },
            "sources": [],
        }
        (root / "config.yaml").write_text(json.dumps(cfg), encoding="utf-8")
        return master, target

    def test_conflict_requires_force_and_preserves_local_skills(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            master, target = self._setup_workspace(root)
            with mock.patch.object(agent_sync, "ROOT", root), \
                 mock.patch.object(agent_sync, "MASTER_DIR", master), \
                 mock.patch.object(agent_sync, "CONFIG_PATH", root / "config.yaml"), \
                 mock.patch.object(agent_sync, "MANIFEST_PATH", master / ".manifest.json"):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    outcomes = agent_sync.cmd_link(argparse.Namespace(agent="a", force=False))
                self.assertIn("[CONFLICT]", buf.getvalue())
                self.assertEqual(outcomes["conflicts"], 1)
                self.assertEqual((target / "AGENTS.md").read_text(encoding="utf-8"), "diverged local")
                self.assertEqual((target / "skills" / "local_only" / "SKILL.md").read_text(encoding="utf-8"), "agent local")

                buf2 = io.StringIO()
                with redirect_stdout(buf2):
                    outcomes2 = agent_sync.cmd_link(argparse.Namespace(agent="a", force=True))
                self.assertEqual(outcomes2["instructions"], 1)
                self.assertEqual((target / "AGENTS.md").read_text(encoding="utf-8"), "master rules")

    def test_copy_status_detects_ok_drifted_and_outdated(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            src = root / "master.md"
            dst = root / "target.md"
            src.write_text("v1", encoding="utf-8")
            dst.write_text("v1", encoding="utf-8")
            manifest = {str(dst): {"mode": "copy", "hash": agent_sync.hash_path(dst)}}

            buf = io.StringIO()
            with redirect_stdout(buf):
                agent_sync._status_one("instructions", dst, src, manifest)
            self.assertIn("OK(copy)", buf.getvalue())

            dst.write_text("local edit", encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                agent_sync._status_one("instructions", dst, src, manifest)
            self.assertIn("DRIFTED", buf.getvalue())

            dst.write_text("v1", encoding="utf-8")
            src.write_text("v2", encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                agent_sync._status_one("instructions", dst, src, manifest)
            self.assertIn("OUTDATED", buf.getvalue())


class CliAndRepoInvariantsTest(unittest.TestCase):
    def test_cli_help_exposes_all_commands(self):
        result = subprocess.run(
            ["uv", "run", str(Path(__file__).with_name("agent_sync.py")), "--help"],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        for cmd in ("init", "link", "status", "diff", "pull", "discover", "add", "sync"):
            self.assertIn(cmd, result.stdout)

    def test_init_creates_expected_layout(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            with mock.patch.object(agent_sync, "ROOT", root), \
                 mock.patch.object(agent_sync, "MASTER_DIR", root / "master"), \
                 mock.patch.object(agent_sync, "CONFIG_PATH", root / "config.yaml"):
                with redirect_stdout(io.StringIO()):
                    agent_sync.cmd_init(argparse.Namespace())
                self.assertTrue((root / "master" / "skills").is_dir())
                self.assertTrue((root / "config.yaml").is_file())

    def test_gitignore_skill_exceptions_are_consistent(self):
        repo_root = Path(__file__).resolve().parent
        lines = (repo_root / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn(".sources/", lines)
        self.assertIn("master/skills/*", lines)
        self.assertIn("master/.manifest.json", lines)
        for line in lines:
            if line.startswith("!master/skills/") and line.endswith("/SKILL.md"):
                skill_name = line.split("/")[2]
                self.assertIn(f"!master/skills/{skill_name}/", lines)
                self.assertIn(f"master/skills/{skill_name}/*", lines)

    def test_config_yaml_schema_is_valid(self):
        repo_root = Path(__file__).resolve().parent
        cfg = yaml.safe_load((repo_root / "config.yaml").read_text(encoding="utf-8"))
        self.assertIsInstance(cfg.get("agents"), dict)
        self.assertIsInstance(cfg.get("sources"), list)
        for agent_name, agent in cfg["agents"].items():
            self.assertTrue("skills_dir" in agent or "instructions" in agent, agent_name)
            if "instructions" in agent:
                self.assertIn("path", agent["instructions"])
                self.assertIn("master", agent["instructions"])


if __name__ == "__main__":
    unittest.main()
