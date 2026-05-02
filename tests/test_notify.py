"""Telegram 알림 helper 단위 테스트 (Phase S).

커버리지:
  1. env 미설정 → False (silent skip)
  2. env 설정 + 정상 응답 → True
  3. env 설정 + non-200 → False
  4. 네트워크 예외 → False
"""
from __future__ import annotations

import httpx
import pytest
import respx

from app.notify import send_telegram


@pytest.fixture(autouse=True)
def _clear_notify_env(monkeypatch):
    monkeypatch.delenv("NOTIFY_TELEGRAM_TOKEN", raising=False)
    monkeypatch.delenv("NOTIFY_TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.delenv("NOTIFY_PROJECT_TAG", raising=False)


def test_silent_skip_when_env_unset():
    assert send_telegram("info", "title", "body") is False


def test_silent_skip_when_only_token_set(monkeypatch):
    monkeypatch.setenv("NOTIFY_TELEGRAM_TOKEN", "x")
    assert send_telegram("info", "t", "b") is False


def test_send_success(monkeypatch):
    monkeypatch.setenv("NOTIFY_TELEGRAM_TOKEN", "tok")
    monkeypatch.setenv("NOTIFY_TELEGRAM_CHAT_ID", "12345")
    with respx.mock(assert_all_called=False) as mock:
        route = mock.post("https://api.telegram.org/bottok/sendMessage").mock(
            return_value=httpx.Response(200, json={"ok": True}),
        )
        assert send_telegram("info", "title", "body") is True
        assert route.called


def test_send_non_200_returns_false(monkeypatch):
    monkeypatch.setenv("NOTIFY_TELEGRAM_TOKEN", "tok")
    monkeypatch.setenv("NOTIFY_TELEGRAM_CHAT_ID", "12345")
    with respx.mock(assert_all_called=False) as mock:
        mock.post("https://api.telegram.org/bottok/sendMessage").mock(
            return_value=httpx.Response(403, text="Forbidden"),
        )
        assert send_telegram("info", "t", "b") is False


def test_send_network_error_returns_false(monkeypatch):
    monkeypatch.setenv("NOTIFY_TELEGRAM_TOKEN", "tok")
    monkeypatch.setenv("NOTIFY_TELEGRAM_CHAT_ID", "12345")
    with respx.mock(assert_all_called=False) as mock:
        mock.post("https://api.telegram.org/bottok/sendMessage").mock(
            side_effect=httpx.ConnectError("boom"),
        )
        assert send_telegram("info", "t", "b") is False


def test_severity_icon_used(monkeypatch):
    """severity 별 prefix 검증 — body 필드 직접 확인."""
    monkeypatch.setenv("NOTIFY_TELEGRAM_TOKEN", "tok")
    monkeypatch.setenv("NOTIFY_TELEGRAM_CHAT_ID", "12345")

    captured = {}

    def _handler(request: httpx.Request) -> httpx.Response:
        import json
        captured.update(json.loads(request.content))
        return httpx.Response(200, json={"ok": True})

    with respx.mock(assert_all_called=False) as mock:
        mock.post("https://api.telegram.org/bottok/sendMessage").mock(side_effect=_handler)
        send_telegram("warning", "T", "B")

    assert "warning" not in captured["text"]  # severity word 자체는 미포함
    assert "[!]" in captured["text"]           # icon prefix 포함
    assert "[home-m4-api]" in captured["text"] # 프로젝트 태그 포함
    assert "*T*" in captured["text"]


def test_project_tag_override(monkeypatch):
    """NOTIFY_PROJECT_TAG override 시 헤더가 갱신된다."""
    monkeypatch.setenv("NOTIFY_TELEGRAM_TOKEN", "tok")
    monkeypatch.setenv("NOTIFY_TELEGRAM_CHAT_ID", "12345")
    monkeypatch.setenv("NOTIFY_PROJECT_TAG", "custom-svc")

    captured = {}

    def _handler(request: httpx.Request) -> httpx.Response:
        import json
        captured.update(json.loads(request.content))
        return httpx.Response(200, json={"ok": True})

    with respx.mock(assert_all_called=False) as mock:
        mock.post("https://api.telegram.org/bottok/sendMessage").mock(side_effect=_handler)
        send_telegram("info", "T", "B")

    assert "[custom-svc]" in captured["text"]
    assert "[home-m4-api]" not in captured["text"]
