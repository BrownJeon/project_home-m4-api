"""Telegram 알림 helper (Phase S).

NOTIFY_TELEGRAM_TOKEN / NOTIFY_TELEGRAM_CHAT_ID 가 모두 설정돼 있을 때만 송신.
미설정 시 silent skip — 운영자가 알림을 끄려면 env 변수를 비워두면 됨.

설계 원칙:
- 부수 효과(network) 가 있으므로 호출부에서 try/except 로 감쌀 필요 없도록
  내부에서 모든 예외를 흡수하고 bool 반환.
- httpx 동기 클라이언트만 사용 — registry _refresh() 가 sync 메서드라 일관성 우선.
- 5초 타임아웃 — 학습 완료 시점에 외부 네트워크 장애로 트리거가 막히지 않도록.
"""
from __future__ import annotations

import logging
import os
from typing import Literal

import httpx

Severity = Literal["info", "warning", "critical"]
log = logging.getLogger(__name__)

_ICONS: dict[str, str] = {"info": "i", "warning": "!", "critical": "!!"}
_PROJECT_TAG = "home-m4-api"


def send_telegram(severity: Severity, title: str, body: str) -> bool:
    """Telegram bot 으로 메시지 송신. env 미설정 시 False (silent skip).

    Returns: True if 200 OK, False otherwise (env 미설정 / 네트워크 실패 / non-200).
    """
    token = os.environ.get("NOTIFY_TELEGRAM_TOKEN", "").strip()
    chat_id = os.environ.get("NOTIFY_TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return False

    icon = _ICONS.get(severity, "")
    project = os.environ.get("NOTIFY_PROJECT_TAG", _PROJECT_TAG).strip() or _PROJECT_TAG
    header = f"[{project}]" + (f"[{icon}]" if icon else "")
    text = f"{header} *{title}*\n{body}"
    try:
        r = httpx.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"},
            timeout=5.0,
        )
        if r.status_code != 200:
            log.warning("telegram non-200: %d %s", r.status_code, r.text[:200])
            return False
        return True
    except (httpx.HTTPError, OSError) as e:
        log.warning("telegram send failed: %s", e)
        return False
