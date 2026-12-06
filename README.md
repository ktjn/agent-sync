# agent-sync

Keep instructions and skills in sync across coding agents from `master/`.

## Shared Obsidian memory

The `obsidian-memory` skill lets local agents recall notes across sessions and save notes when you explicitly ask. Each agent runs the same helper through its shell. The helper starts [MCPVault](https://github.com/bitbonsai/mcpvault) with the dedicated `Agent Memory` folder as its root.

1. Create an `Agent Memory` folder inside your Obsidian vault. For the `Cloud` vault, select `Cloud/Agent Memory` as the root.
2. With Node.js 22.12 or newer, pnpm and uv available, create `~/.agent-sync/mcpvault` and run `pnpm add --save-exact @bitbonsai/mcpvault@0.18.9` in that directory.
3. Create `~/.agent-sync/obsidian-memory.json` with absolute paths for this machine. For example, on Windows use forward slashes in the JSON strings.

   ```json
   {
     "root": "C:/Users/example/Vaults/Cloud/Agent Memory",
     "server": "C:/Users/example/.agent-sync/mcpvault/node_modules/@bitbonsai/mcpvault/dist/server.js"
   }
   ```

4. From the agent-sync checkout, run `uv run agent_sync.py link` to distribute the managed skills and instructions. Start a fresh agent session to discover the skill.
5. To check the connection without saving a note, run `uv run --script master/skills/obsidian-memory/memory.py search "setup check"` from the checkout. An empty folder returns no matches.

## Credits

`master/AGENTS.md` is adapted from [Anbeeld/AGENTS.md](https://github.com/Anbeeld/AGENTS.md).

## License

[MIT](LICENSE)
