"""Anthropic client construction takes exactly one credential.

The Anthropic SDK treats every credential argument that is not ``None`` as
passed and rejects a constructor receiving more than one of ``api_key``,
``auth_token``, ``credentials``, ``config`` or ``profile`` (anthropic 2.0+).
The provider used to pass ``auth_token=""`` next to ``api_key`` to keep
``ANTHROPIC_AUTH_TOKEN`` from winning, but an explicit ``api_key`` already
stops the SDK from reading the environment, so only the key may be passed.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import anthropic

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.providers.anthropic import AnthropicProvider


class _RecordingClient:
    instances: list["_RecordingClient"] = []

    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.api_key = kwargs.get("api_key")
        self.auth_token = kwargs.get("auth_token")
        _RecordingClient.instances.append(self)

    async def close(self) -> None:
        return None


def test_the_api_key_is_the_only_credential_passed(
    monkeypatch,
) -> None:
    _RecordingClient.instances.clear()
    monkeypatch.setattr(anthropic, "AsyncAnthropic", _RecordingClient)

    AnthropicProvider(api_key="test-key")

    [client] = _RecordingClient.instances
    assert client.kwargs["api_key"] == "test-key"
    assert "auth_token" not in client.kwargs


def test_the_real_client_accepts_the_provider_key() -> None:
    provider = AnthropicProvider(api_key="test-key")

    assert provider._client.api_key == "test-key"
    assert provider._client.auth_token is None
