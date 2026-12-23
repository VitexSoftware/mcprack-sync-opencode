# mcprack-sync-opencode

Set up [OpenCode](https://opencode.ai) from a [mcprack](https://github.com/VitexSoftware/mcprack)
instance: your selected MCP servers, the LLM mcprack advertises and your Agent Skills.

## Install

```bash
sudo apt install mcprack-sync-opencode
```

## Use

Create a personal API token at `<mcprack>/account/tokens` (preset for client
sync tools; `llm:access` is needed for the LLM gateway).

```bash
mcprack-sync-opencode configure --url https://mcprack.example.com
mcprack-sync-opencode sync --dry-run
mcprack-sync-opencode sync
```

- `--set-default` makes mcprack's model the default; without it the default is
  set only when there is none.
- `--no-llm` leaves providers and model alone.
- `--preset <group>` switches a server group on.

Automatic hourly sync:

```bash
systemctl --user enable --now mcprack-sync-opencode.timer
```

## What it writes

In `~/.config/opencode` (or `$XDG_CONFIG_HOME/opencode`):

- `opencode.json` - `mcp`, `provider.mcprack`, `model`. Your own entries are kept.
- `mcprack-token`, `mcprack-llm-key` - credentials, mode `0600`; the config only
  refers to them with `{file:./...}`.
- `skills/` - your selected Agent Skills.

`opencode.jsonc` is never changed. It overrides `opencode.json`, so the tool warns
when it sets `mcp`, `provider` or `model`.

## Security

The answer of mcprack is validated first: remote servers only, on mcprack's own
origin, and no `{env:}`/`{file:}` substitution from the server. A changed LLM
address is not followed without `--set-default`.

## License

MIT
