---
tags:
  - type/board
---
# 칸반 보드

## Backlog

## Todo


## Doing






## Review

## Done

- [[task-015-chat-kb-scope-check]] — `/v1/chat` 의 `kb_collections`·자동 augment 기본 컬렉션에 키 범위 검사(범위 밖 forbidden, 채팅 계속). 영향 조사상 깨지는 소비처 없음, 운영 반영 `8d2fbd6`·운영 실측 forbidden 확인. Codex C2 시간 초과(재실행은 사용자 결정)

- [[task-014-kb-scoped-manage-store-text]] — TheSecondBrain 의미 검색용 KB 변경: 관리 키의 접두사 컬렉션 생성·삭제·본문 미저장 upsert·메타 필터 삭제·검색 캐시 세대 + 전용 키 2개(dev·prod) 운영 반영(cb769c4·fcebffb)

- [[task-013-ocr-image-endpoint]] — TheSecondBrain OCR 전용 진입점(TLS :8300, Apple Vision) 운영 반영·실제 경로 13장 178/199·워치독·배포 단계·nginx 외부 차단 확인 완료(c90bc3e·674f888)

- [[task-012-qdrant-backup-restore-verification]] — 자동백업13개 격리복원·14,109포인트전체데이터·39검색동등·원본해시/운영가드유지·정상종료/독립QA 완료

- [[task-011-qdrant-scheduled-backup]] — Qdrant 매일04:00KST 자동백업 등록·실제cron13개성공/삭제0·임시항목제거·기존cron보존·독립QA 완료

- [[task-010-m4-service-launchdaemon-migration]] — 중복 Ollama 정리·Ollama/Redis/Qdrant LaunchDaemon 이전·무GUI 재부팅 후 실제 키/KB/모델/GPU/TTS·독립 QA 완료 (OpenClaw 제외, task-010 완료 당시 자동백업 미등록 → 이후 task-011에서 등록, 원본 최소12/02 06:43 KST보존·삭제별도승인)
- [[task-005-kb-collection-delete-orphan]] — KB 컬렉션 삭제 정합성·force 삭제·생성 시 고아 감지 (developer → reviewer PASS-with-conditions → 배포 `729c559`, 실제 고아 정리·재생성 확인)

- ✅ **[task-002, 2026-08-28] Ollama read 타임아웃 계층화 + 타임아웃 504 구분 + 동일계열 전수점검** — **배포 대기(commit/push 없음)**
  → [[task-002-ollama-timeout-504]] 참조. VoiceVault 인계 결함. 단일 `read=300` 을 연산별
  (tags 15 / embed 60 / chat·generate 600 / delete 30)로 분리 + `X-LLM-Read-Timeout` 헤더(상한 900)
  + `app/errors.py` 전역 핸들러로 504/503/502 구분. 전수점검에서 async 라우트 내 동기 httpx 블로킹
  2건·Qdrant 실효 5초·eval 하네스 60초를 추가 발견·수정. Reviewer CONDITIONAL_PASS(Critical 0),
  Tester 1차 반려 후 재작업 → PASS. **Leader 실측 284 passed / 1 skipped, HEAD `1048a6f` 그대로.**
  R4 배포경로 드리프트는 **없음**(`.env` 심볼릭 링크 공유) — 대신 학습데이터 고아화·Qdrant 백업 cron 부재 발견.

- ✅ **[task-001, 2026-08-19] 포트 8000 표준화 + git push 자동배포 구축**
  → [[task-001-deploy-automation-port-8000]] 참조. M4가 SSH로 살아있는 세션에서 직접 마이그레이션
  전 단계(git clone 전환·포트 8001→8000 전환·StockInvest `.env` 되돌리기·워치독 실측 대조·죽은
  launchd 정리)를 실행·검증 완료. 도중 `requirements.txt` 구버전 핀으로 인한 배포 실패도 발견·수정.
  bjj-trainning 폴백 기본값도 함께 정리(`328fe29`, bjj-trainning repo).
