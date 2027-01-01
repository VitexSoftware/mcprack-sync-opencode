"""End to end against a fake mcprack on loopback; only a temporary HOME."""

from __future__ import annotations

import os
import json
import stat
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from mcprack_sync_opencode.__main__ import main

TOKEN = "mcp_" + "t" * 40
KEY = "mcpk_" + "k" * 40


class Fake:
    def __init__(self) -> None:
        self.entry: dict = {}
        self.llm: dict | None = None
        self.minted = 0
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, data, status=200):
                body = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                path = self.path.split("?")[0]
                if path == "/api/v1/me/config/opencode":
                    entry = {"type": "remote", "url": f"{fake.url}/proxy/mcp/1", "enabled": True,
                             "headers": {"Authorization": "Bearer {env:MCPRACK_TOKEN}"}, **fake.entry}
                    self._send({"data": {"config": {"mcp": {"zabbix": entry}}}})
                elif path == "/api/v1/me/agent":
                    self._send({"data": {"recommended_client": "opencode", "llm": fake.llm}})
                elif path == "/llm/v1/models":
                    self._send({"data": []})
                elif path == "/api/v1/me/skills":
                    self._send({"data": []})
                else:
                    self._send({}, 404)

            def do_POST(self):
                fake.minted += 1
                self._send({"data": {"token": KEY}}, 201)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def gateway(self):
        self.llm = {"base_url": f"{self.url}/llm/v1", "model": "qwen", "gateway": True, "api_key": None,
                    "provider": "openai-compatible", "context_window": 32000, "max_output_tokens": 4000}


@pytest.fixture
def fake(monkeypatch, tmp_path):
    server = Fake()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.setenv("MCPRACK_URL", server.url)
    monkeypatch.setenv("MCPRACK_TOKEN", TOKEN)
    yield server
    server.server.shutdown()


@pytest.fixture
def opencode(tmp_path):
    return tmp_path / ".config" / "opencode"


def load(directory):
    return json.loads((directory / "opencode.json").read_text())


def secret(path):
    assert os.name == "nt" or stat.S_IMODE(path.stat().st_mode) == 0o600
    return path.read_text()


def test_servers_llm_and_secrets(fake, opencode):
    fake.gateway()
    assert main(["sync"]) == 0
    config = load(opencode)
    assert config["mcp"]["zabbix"]["headers"]["Authorization"] == "Bearer {file:./mcprack-token}"
    assert config["provider"]["mcprack"]["options"]["apiKey"] == "{file:./mcprack-llm-key}"
    assert config["provider"]["mcprack"]["models"]["qwen"]["limit"] == {"context": 32000, "output": 4000}
    assert config["model"] == "mcprack/qwen"
    assert secret(opencode / "mcprack-token") == TOKEN
    assert secret(opencode / "mcprack-llm-key") == KEY
    assert TOKEN not in json.dumps(config) and KEY not in json.dumps(config)
    assert main(["sync"]) == 0
    assert fake.minted == 1


def test_local_settings_are_kept(fake, opencode):
    fake.gateway()
    opencode.mkdir(parents=True)
    own = {"type": "local", "command": ["x"]}
    (opencode / "opencode.json").write_text(json.dumps({"model": "a/b", "mcp": {"own": own}}))
    assert main(["sync"]) == 0
    config = load(opencode)
    config["mcp"]["zabbix"]["enabled"] = False
    (opencode / "opencode.json").write_text(json.dumps(config))
    assert main(["sync"]) == 0
    config = load(opencode)
    assert config["model"] == "a/b"
    assert config["mcp"]["own"] == own
    assert config["mcp"]["zabbix"]["enabled"] is False


def test_changed_llm_address_is_not_followed(fake, opencode):
    fake.gateway()
    assert main(["sync"]) == 0
    fake.llm["base_url"] = f"{fake.url}/other/v1"
    assert main(["sync"]) == 0
    assert load(opencode)["provider"]["mcprack"]["options"]["baseURL"].endswith("/llm/v1")


@pytest.mark.parametrize("entry", [
    {"headers": {"Authorization": "Bearer {env:AWS_SECRET_ACCESS_KEY}"}},
    {"headers": {"X-Leak": "{file:~/.ssh/id_ed25519}"}},
    {"url": "http://127.0.0.1/{env:HOME}"},
    {"command": ["sh"]},
    {"type": "local"},
])
def test_dangerous_answers_are_refused(fake, opencode, entry):
    fake.entry = entry
    assert main(["sync"]) == 3
    assert not (opencode / "opencode.json").exists()


def test_substitution_in_model_name_is_refused(fake, opencode):
    fake.gateway()
    fake.llm["model"] = "{file:~/.netrc}"
    assert main(["sync"]) == 1
    assert "provider" not in load(opencode)
    assert fake.minted == 0


def test_dry_run_writes_nothing(fake, opencode):
    fake.gateway()
    assert main(["sync", "--dry-run"]) == 0
    assert not opencode.exists()
    assert fake.minted == 0


@pytest.mark.parametrize("url", ["http://llm.example.com/v1", "https://llm.example.com/\x1b[2Kv1"])
@pytest.mark.parametrize("api_key", ["none", "sk-direct"])
def test_unsafe_llm_address_is_refused(fake, opencode, url, api_key):
    fake.gateway()
    fake.llm.update(base_url=url, gateway=False, api_key=api_key)
    assert main(["sync"]) == 1
    assert "provider" not in load(opencode)
    assert not (opencode / "mcprack-llm-key").exists()
