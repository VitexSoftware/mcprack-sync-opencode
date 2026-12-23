# mcprack-sync-opencode

Sync of MCP servers, the LLM and Agent Skills from mcprack into OpenCode. Shared
behaviour (API, validation, merge, skills) lives in `../mcprack-client`; keep
only OpenCode specifics here.

- OpenCode substitutes `{env:}`/`{file:}` anywhere in its config: text from the
  server must never carry them.
- The format is OpenCode 1.x (`mcp.<name>` with `enabled`), as mcprack renders
  it. OpenCode 2 `mcp.servers` is not supported.
- `opencode.jsonc` belongs to the user; never write it.
- Tests: `python3 -m pytest` with `mcprack-client` installed; never touch the
  real `~/.config/opencode`.
