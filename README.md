# agent-sync

Keep instructions and skills in sync across multiple coding agents (Claude
Code, Codex, Copilot CLI, opencode, Junie, pi, Antigravity, ...) from one
git-tracked master.

- **One master, many agents.** `master/AGENTS.md` is the canonical
  instructions file; each agent's own instructions file (`CLAUDE.md`,
  `AGENTS.md`, ...) is linked to it. `master/skills/<name>/` is the canonical
  copy of each skill; each agent's `skills/<name>` is linked to it.
- **Per-skill linking, not whole-directory.** Skills installed only for one
  agent (e.g. a codex-specific plugin) are left alone — only skills present in
  master get linked out.
- **Symlink with fallbacks.** Tries a real symlink first; on Windows without
  Developer Mode/admin it uses an NTFS junction for skill dirs and a hardlink
  for the instructions file (same volume), then a tracked copy + content hash
  as a last resort. Copies are detected as drifted (`status`) once master
  changes, and refreshed on the next `link`.
- **Skills pulled from git sources.** Point at any repo with `SKILL.md` files
  (flat or nested under category folders) and pull/update/discover/adopt
  skills from it.
- **Upstream skill payloads are not versioned here.** Most content under
  `master/skills/` is gitignored and supplied by upstream sources. Four customized
  `SKILL.md` entrypoints (antfu, browse-chrome, frontend-design, and
  using-git-worktrees) are exempted so local guidance can be reviewed and versioned
  alongside the tool, configuration, and shared instructions.

## Requirements

- [uv](https://docs.astral.sh/uv/) (runs the script's inline PEP 723
  dependencies automatically)
- `git` on `PATH`

## Setup

```sh
uv run agent_sync.py init
```

Creates `master/` and an empty `config.yaml`. Edit `config.yaml` to describe
your agents and skill sources:

```yaml
agents:
  claude:
    instructions:
      path: "~/.claude/CLAUDE.md"
      master: "AGENTS.md"
    skills_dir: "~/.claude/skills"
  codex:
    instructions:
      path: "~/.codex/AGENTS.md"
      master: "AGENTS.md"
    skills_dir: "~/.codex/skills"

sources:
  - name: antfu-skills
    url: "https://github.com/antfu/skills.git"
    subdir: "skills"
    mode: multi   # repo contains many skills under subdir (flat or nested)
```

## Commands

| Command | What it does |
|---|---|
| `link [--agent NAME] [--force]` | Symlink/junction/hardlink/copy each agent's instructions + skills from master. `--force` overwrites a drifted instructions file. |
| `status [--agent NAME]` | Show link/copy/drift state per agent. |
| `diff <agent> [--skill NAME]` | Diff an agent's instructions (or one skill) against master. |
| `pull [--source NAME] [--add SKILL]` | Refresh already-adopted skills from their source repos. |
| `discover [--source NAME]` | List skills available in a source but not yet in master. |
| `add <skill> [--source NAME]` | Adopt a newly discovered skill into `master/skills/`. |
| `sync` | `pull` all sources, `link` all agents, then summarize the outcomes. |

Typical flow after editing an instructions file or wanting upstream skill
updates:

```sh
uv run agent_sync.py status         # see what's drifted
uv run agent_sync.py pull           # refresh installed skills from sources
uv run agent_sync.py link           # relink everything
```

## Adding a new skill from a source

```sh
uv run agent_sync.py discover --source antfu-skills   # see what's new
uv run agent_sync.py add vue --source antfu-skills     # adopt it
uv run agent_sync.py link                              # sync to all agents
```

## Notes

- Do not edit skills in `master/skills/` that come from a source: they are
  upstream content, are gitignored, and `pull`/`sync` replace the whole folder.
  Local edits are lost on the next update. Put local rules in `master/AGENTS.md`,
  a separate non-sourced skill, or a fork of the source repo instead.
- Customized skill entrypoints contain local selection, scope, and safety guidance.
  The current `pull`/`sync` commands replace skill folders and can overwrite these
  customizations. Review and preserve local changes before updating their sources.

- Windows symlinks require Developer Mode or an elevated shell. Without them,
  `link` creates junctions for skill dirs and a hardlink for the instructions
  file, so edits still hit one file; targets on another volume fall back to a
  tracked copy. A hardlink can be broken when git rewrites `master/AGENTS.md`;
  the next `link` restores it. Re-run `link` with Developer Mode enabled to
  upgrade to real symlinks.
- A real, unmanaged skill folder already in an agent's `skills_dir` (not
  previously linked from master) is left untouched and reported as `[local]`.
- Instructions-file conflicts (an agent's file has diverged from master) are
  never silently overwritten; `link` reports `[CONFLICT]` and requires
  `--force`.

## Credits

`master/AGENTS.md`'s global instructions are adapted from
[Anbeeld/AGENTS.md](https://github.com/Anbeeld/AGENTS.md).

## License

[MIT](LICENSE)
