"""The `provider.mcprack` entry of opencode.json for the LLM mcprack
advertises - the same shape mcprack's own OpenCode setup page prints."""

from __future__ import annotations

import re
from typing import Any

PROVIDER = "mcprack"
# OpenCode substitutes these anywhere in the config text: coming from the
# server they would read the user's environment or files.
SUBSTITUTIONS = ("{env:", "{file:")
# The address is printed to the terminal: no control or look-alike characters.
_PLAIN_URL = re.compile(r"[\x21-\x7e]+")


def has_substitution(value: Any) -> bool:
    if isinstance(value, str):
        return any(marker in value for marker in SUBSTITUTIONS)
    if isinstance(value, dict):
        return any(has_substitution(k) or has_substitution(v) for k, v in value.items())
    if isinstance(value, list):
        return any(has_substitution(item) for item in value)
    return False


class EndpointChange(Exception):
    """mcprack advertises another LLM address than the configured one. Every
    prompt would go there, so a scheduled sync does not switch on its own."""

    def __init__(self, old: str, new: str):
        super().__init__(f"{old} -> {new}")
        self.old, self.new = old, new


def configured_url(existing: dict[str, Any]) -> str:
    try:
        return str(existing["provider"][PROVIDER]["options"]["baseURL"]).strip()
    except (KeyError, TypeError):
        return ""


def model_entries(llm: dict[str, Any]) -> dict[str, dict[str, Any]]:
    models = {}
    for model in llm.get("models") or [{"id": llm["model"], **llm}]:
        entry: dict[str, Any] = {"name": model.get("name") or model["id"]}
        # OpenCode wants both halves of `limit` and of `cost`.
        if model.get("context_window") and model.get("max_output_tokens"):
            entry["limit"] = {"context": model["context_window"], "output": model["max_output_tokens"]}
        price = model.get("pricing")
        if price:
            entry["cost"] = {
                "input": price["input"], "output": price["output"],
                "cache_read": price["cacheRead"], "cache_write": price["cacheWrite"],
            }
        models[model["id"]] = entry
    return models


def merge_provider(
    existing: dict[str, Any], llm: dict[str, Any], *, api_key: str, set_default: bool
) -> tuple[dict[str, Any], list[str]]:
    """(new opencode.json content, human-readable changes). `api_key` is what
    goes into the file: a `{file:...}` reference or "none". The default model is
    set only when there is none, or with `set_default`."""
    if has_substitution(llm):
        raise ValueError("mcprack advertises an LLM setting with an OpenCode substitution - refused")
    if not _PLAIN_URL.fullmatch(llm["base_url"]):
        raise ValueError("mcprack advertises an LLM address with unexpected characters - refused")
    old_url = configured_url(existing)
    if old_url and old_url.rstrip("/") != llm["base_url"].rstrip("/") and not set_default:
        raise EndpointChange(old_url, llm["base_url"])

    data = dict(existing or {})
    providers = dict(data["provider"]) if isinstance(data.get("provider"), dict) else {}
    old = providers.get(PROVIDER) if isinstance(providers.get(PROVIDER), dict) else {}
    old_options = old.get("options") if isinstance(old.get("options"), dict) else {}
    old_models = old.get("models") if isinstance(old.get("models"), dict) else {}
    headers = old_options.get("headers") if isinstance(old_options.get("headers"), dict) else {}
    models = {
        model_id: {**old_models[model_id], **entry} if isinstance(old_models.get(model_id), dict) else entry
        for model_id, entry in model_entries(llm).items()
    }
    wanted = {
        **old,
        "npm": "@ai-sdk/openai-compatible",
        "name": old.get("name") or PROVIDER,
        "options": {
            **old_options,
            "baseURL": llm["base_url"],
            "apiKey": api_key,
            "headers": {**headers, "X-MCPRack-Client": "opencode"},
        },
        "models": models,
    }

    changes = []
    if wanted != old:
        providers[PROVIDER] = wanted
        data["provider"] = providers
        changes.append(f"provider {PROVIDER}: {len(models)} model(s) @ {llm['base_url']}")
    default = f"{PROVIDER}/{llm['model']}"
    current = data.get("model")
    if (set_default or not current) and current != default:
        data["model"] = default
        changes.append(f"default model: {current or '(none)'} -> {default}")
    return data, changes
