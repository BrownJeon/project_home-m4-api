#!/usr/bin/env bash
# Agent Vault: Codex SubagentStop/Stop 시점의 가벼운 게이트.
# 오늘 하루 동안 이 프로젝트의 agent-vault에 아무 기록도 없으면 완료 처리를 막고 기록을 요구한다.
# 오늘 날짜의 로그가 하나라도 있으면(즉 하루 중 첫 완료 건을 통과시키면) 그 뒤로는 통과시킨다.
set -euo pipefail

# 같은 이벤트의 이중 등록 호출(전역·프로젝트 설정 표기 차이)은 한 번만 처리한다 — ISS-0007, hook-dedupe.sh
. "$(dirname "${BASH_SOURCE[0]}")/hook-dedupe.sh"
hook_dedupe

# 읽기 전용 실행은 기록할 수 없어 막으면 같은 답을 되풀이하다 시간 상한에 걸린다(home-m4-api task-015 C2, 2026-11-21).
# 공용 Codex 검토 래퍼(.claude/tools/codex-review/codex-review.sh)가 AGENT_VAULT_LOG_GATE=off 를 넘긴다. 일반 세션에서는 쓰지 않는다.
if [ "${AGENT_VAULT_LOG_GATE:-}" = off ]; then exit 0; fi

project_dir="${CODEX_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}"
vault="$project_dir/agent-vault"

[ -d "$vault" ] || exit 0

today="$(date +%F)"
log="$vault/20-Log/${today}.md"

if [ ! -f "$log" ]; then
  echo "오늘(${today}) agent-vault/20-Log/${today}.md 에 아직 기록이 없습니다. 완료 처리 전에 '- [HH:MM][역할] task-<id> 완료 → [[task-<id>-<slug>]] 참고' 한 줄을 append하세요(경로가 아니라 위키링크로). (규약: docs/agent-vault-protocol.md)" >&2
  exit 2
fi

exit 0
