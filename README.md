# mcprack-sync-opencode

Set up [OpenCode](https://opencode.ai) from a [mcprack](https://github.com/VitexSoftware/mcprack)
instance: the server groups you choose, the LLM mcprack advertises and your Agent Skills.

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
- `--group <group>` registers that server group.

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

## Server groups

Only the mcprack server groups you choose are registered, one entry
`mcprack-<group>` per group (create groups at `<mcprack>/groups`).

```bash
mcprack-sync-opencode sync                 # asks which groups, then for confirmation
mcprack-sync-opencode sync --group NAME    # no questions; repeatable
```

The choice is remembered. Unattended runs use it and never add a group by
themselves; without a confirmed choice they change nothing. After a sync in a
terminal you are offered the hourly systemd user timer.

## Windows

In PowerShell:

```powershell
winget install --id astral-sh.uv -e
```

Then in a new PowerShell window, where `uv` is on `PATH`:

```powershell
uv tool install mcprack-sync-opencode
uvx mcprack-sync-opencode configure --url https://mcprack.example.com
uvx mcprack-sync-opencode sync
```

`configure` asks for your personal API token; do not put it on the command line.
A `sync` in a terminal offers an hourly scheduled task. To remove it:

```powershell
schtasks /Delete /TN mcprack-sync-opencode /F
```

- Synced configuration: `%USERPROFILE%\.config\opencode\opencode.json`
- Tool settings, including the token: `%USERPROFILE%\.config\mcprack\client.env`

These files are protected by the permissions of your user profile; there are no
Unix file modes on Windows.

## License

MIT
