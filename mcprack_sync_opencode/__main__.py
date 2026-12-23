"""mcprack-sync-opencode: OpenCode's MCP servers and LLM from mcprack."""

from __future__ import annotations

import argparse
import socket
import sys
from pathlib import Path
from typing import Any

from mcprack_client.api import McprackApiError, create_llm_key, fetch_agent, llm_key_works
from mcprack_client.cli import run_cli
from mcprack_client.validate import origin_of, transport_is_acceptable
from mcprack_client.write import ConcurrentModification, atomic_write_json, file_signature, load_json_file

from .paths import config_path, skills_dir
from .provider import EndpointChange, configured_url, has_substitution, merge_provider
from .secretfile import LLM_KEY_FILE, TOKEN_FILE, read_secret, reference, write_secret

SERVER_AUTHORIZATION = "Bearer {env:MCPRACK_TOKEN}"
REMOTE_KEYS = frozenset({"type", "url", "enabled", "headers"})
# Keys of OpenCode's `mcp` object that are settings, not servers.
RESERVED_NAMES = frozenset({"servers", "timeout"})
# What the user sets on a server; a sync never overrides it.
KEEP_LOCAL = frozenset({"enabled", "timeout", "oauth"})


class Sync:
    """One run: what the server list needs, remembered for after the merge."""

    def __init__(self) -> None:
        self.needs_token = False

    def prepare(self, remote: dict[str, Any], settings: Any) -> dict[str, Any]:
        """Refuse what the shared validation does not know about OpenCode."""
        servers = remote.get("mcp")
        if not isinstance(servers, dict):
            # Never let an unexpected answer look like "no servers selected",
            # which would remove every managed one.
            raise SystemExit(f"mcprack: the answer from {settings.url} has no mcp - nothing was written")
        prepared = {}
        for name, entry in servers.items():
            if isinstance(entry, dict):
                problems = [key for key in entry if key not in REMOTE_KEYS]
                if name in RESERVED_NAMES:
                    problems.append("the name is an OpenCode setting")
                if "enabled" in entry and not isinstance(entry["enabled"], bool):
                    problems.append("enabled is not a boolean")
                checked = dict(entry)
                headers = checked.get("headers")
                if isinstance(headers, dict):
                    checked["headers"] = {
                        k: v for k, v in headers.items()
                        if not (k == "Authorization" and v == SERVER_AUTHORIZATION)
                    }
                if has_substitution({name: checked}):
                    problems.append("contains an OpenCode {env:}/{file:} substitution")
                # An unknown key makes the shared validation refuse the answer.
                entry = {**entry, **{f"refused: {problem}": True for problem in problems}}
            prepared[name] = entry
        return {**remote, "mcp": prepared}

    def transform(self, remote: dict[str, Any], settings: Any) -> dict[str, Any]:
        """Point the token header at the token file (OpenCode reads no .env)."""
        servers = {}
        for name, entry in remote["mcp"].items():
            if entry.get("headers", {}).get("Authorization") == SERVER_AUTHORIZATION:
                self.needs_token = True
                header = f"Bearer {reference(TOKEN_FILE)}"
                entry = {**entry, "headers": {**entry["headers"], "Authorization": header}}
            servers[name] = entry
        return {**remote, "mcp": servers}

    def after(self, args: argparse.Namespace, settings: Any) -> int:
        target = Path(args.config or config_path())
        _warn_jsonc(target)
        status = 0
        if self.needs_token:
            path = target.parent / TOKEN_FILE
            try:
                if write_secret(path, settings.token, dry_run=args.dry_run):
                    print(f"{'would store' if args.dry_run else 'stored'}:    the API token in {path}")
            except (ValueError, OSError) as exc:
                print(str(exc), file=sys.stderr)
                status = 1
        status = sync_llm(args, settings, target) or status
        if not args.dry_run:
            print("note:      restart OpenCode to pick up the changes")
        return status


def _warn_jsonc(target: Path) -> None:
    """opencode.jsonc wins over opencode.json; it has comments, so we leave it."""
    jsonc = target.with_suffix(".jsonc")
    if target.suffix != ".json" or not jsonc.is_file():
        return
    text = jsonc.read_text(encoding="utf-8", errors="replace")
    keys = [key for key in ("mcp", "provider", "model") if f'"{key}"' in text]
    if keys:
        print(f"warning:   {jsonc} also sets {', '.join(keys)} and overrides {target.name}", file=sys.stderr)


def gateway_key(
    args: argparse.Namespace, settings: Any, llm: dict[str, Any], current: str, same_url: bool
) -> str:
    """This installation's key for the mcprack LLM gateway: the stored one while
    the gateway accepts it, otherwise a new one. It is a mcprack credential, so
    it only goes to mcprack's own origin."""
    own = {origin_of(u) for u in (settings.url, *settings.trusted_origins)} - {None}
    if origin_of(llm["base_url"]) not in own:
        raise ValueError(
            f"mcprack advertises its LLM gateway at {llm['base_url']}, outside {settings.url} - "
            "no key is sent there"
        )
    if same_url and current.startswith("mcpk_"):
        if llm_key_works(llm["base_url"], current, allow_insecure=settings.allow_insecure):
            return current
        print("llm:       the gateway no longer accepts the stored key - getting a new one")
    if args.dry_run:
        print("llm:       would get a personal key for the LLM gateway")
        return current or "new-key"
    try:
        created = create_llm_key(
            settings.url, settings.token, client="opencode", host=socket.gethostname(),
            allow_insecure=settings.allow_insecure,
        )
    except McprackApiError as exc:
        if exc.status == 403:
            raise ValueError(
                "the sync token may not create LLM keys - create a token with scopes config:read and "
                f"llm:access at {settings.url}/account/tokens, then run configure again"
            ) from exc
        if exc.status == 404:
            raise ValueError(f"the LLM gateway is not enabled on {settings.url}") from exc
        raise
    print("llm:       got a personal key for the LLM gateway")
    return created["token"]


def sync_llm(args: argparse.Namespace, settings: Any, target: Path) -> int:
    if args.no_llm:
        return 0
    try:
        llm = fetch_agent(settings.url, settings.token, allow_insecure=settings.allow_insecure)["llm"]
    except McprackApiError as exc:
        if exc.status == 404:
            print("llm:       this mcprack does not advertise an LLM (older version) - skipped")
            return 0
        print(f"llm:       {exc}", file=sys.stderr)
        return 1
    if llm is None:
        print("llm:       mcprack advertises no LLM - provider settings left alone")
        return 0

    # Prompts and the key go there, whoever issued the key.
    if not transport_is_acceptable(llm["base_url"], allow_insecure=settings.allow_insecure):
        print("llm:       mcprack advertises the LLM over plain http - refused (see --allow-insecure)", file=sys.stderr)
        return 1
    key_path = target.parent / LLM_KEY_FILE
    gateway = llm.get("gateway") and not llm.get("api_key")
    needs_key = gateway or llm.get("api_key") not in (None, "", "none")
    api_key = reference(LLM_KEY_FILE) if needs_key else "none"

    def merge(existing):
        return merge_provider(existing, llm, api_key=api_key, set_default=args.set_default)

    try:
        existing = load_json_file(target)
        # Checked before any key is minted or stored for a refused address.
        _data, changes = merge(existing)
        if needs_key:
            if gateway:
                same_url = configured_url(existing).rstrip("/") == llm["base_url"].rstrip("/")
                key = gateway_key(args, settings, llm, read_secret(key_path), same_url)
            else:
                key = llm["api_key"]
            if write_secret(key_path, key, dry_run=args.dry_run):
                print(f"llm:       {'would store' if args.dry_run else 'stored'} the key in {key_path}")
        if changes and not args.dry_run:
            for _attempt in range(3):
                signature = file_signature(target)
                data, _changes = merge(load_json_file(target))
                try:
                    atomic_write_json(target, data, backup=True, expect_signature=signature)
                    break
                except ConcurrentModification:
                    continue
            else:
                print(f"{target} keeps changing - the LLM was not written, try again", file=sys.stderr)
                return 1
    except EndpointChange as exc:
        print(
            f"llm:       mcprack now advertises {exc.new}, OpenCode uses {exc.old} - NOT changed; run "
            "`mcprack-sync-opencode sync --set-default` if you trust the new address",
            file=sys.stderr,
        )
        return 0
    except (McprackApiError, ValueError, OSError) as exc:
        print(f"llm:       {exc}", file=sys.stderr)
        return 1
    for change in changes:
        print(f"llm:       {change}")
    return 0


def _extend_sync(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--no-llm", action="store_true", help="Leave OpenCode's providers and model alone")
    parser.add_argument(
        "--set-default",
        action="store_true",
        help="Make mcprack's model the default (done automatically when there is none); "
        "also accepts a changed LLM address, which a plain sync refuses",
    )


def _switches_group(argv: list[str]) -> bool:
    return any(arg == "--preset" or arg.startswith("--preset=") for arg in argv)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    sync = Sync()
    return run_cli(
        prog="mcprack-sync-opencode",
        description=(
            "Keep OpenCode in sync with mcprack: the MCP servers you selected, the LLM "
            "mcprack advertises (opencode.json) and your Agent Skills."
        ),
        tool="opencode",
        api_client="opencode",
        # The sync has a token: ask for it on OAuth instances too.
        auth="token",
        servers_key="mcp",
        resolve_config_path=config_path,
        argv=argv,
        extra_types=frozenset({"remote"}),
        extra_keys=frozenset({"enabled"}),
        # Switching a server group has to be able to turn a server on again.
        keep_local_keys=KEEP_LOCAL - {"enabled"} if _switches_group(argv) else KEEP_LOCAL,
        extend_sync_parser=_extend_sync,
        prepare_remote=sync.prepare,
        transform_remote=sync.transform,
        after_sync=sync.after,
        resolve_skills_dir=skills_dir,
    )


if __name__ == "__main__":
    raise SystemExit(main())
