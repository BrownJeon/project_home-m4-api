---
task_id: task-013
title: TheSecondBrain 용 OCR 전용 엔드포인트(Apple Vision, 별도 TLS 포트)
status: todo
waiting: [착수 전 저장소 정리 확인, 운영 변경 사전 고지, 배포 사용자 승인]
roles_involved: [leader, developer, reviewer, tester, judge, codex]
related_tasks: [task-001, task-010]
tags:
  - type/task
  - domain/api
  - domain/ocr
  - domain/security
  - domain/deploy
aliases:
  - OCR 엔드포인트
  - ocr-image-endpoint
  - SecondBrain OCR
execution_context:
  schema_version: 1
  origin_tool: claude
  current_tool: claude
  current_procedure: claude_standard
  current_scope: "TheSecondBrain 하위 세션(Claude)이 사용자 지시 'home-m4-api OCR task 만들어줘'로 task 이력서·보드 Todo·로드맵 예정 항목·로그 1줄만 작성. 구현·시험·M4/Ubuntu 접속·키 발급·배포·commit/push 미착수. 착수 시 이 프로젝트 Leader 가 judge intake 부터 진행"
  last_event_id: exec-001
roadmap: linked
created: 2026-11-20
updated: 2026-11-20
---

# task-013 — TheSecondBrain 용 OCR 전용 엔드포인트

## 실행 도구·절차 이력

| 이벤트 ID | 시각(KST) | 사건 | 이전 → 현재 담당 / 절차 | 범위·남은 일 | 근거 |
|---|---|---|---|---|---|
| exec-001 | 2026-11-20 14:20 | task 이력서 작성(미착수) | 없음 → claude / claude_standard | 이력서·보드 Todo·로드맵 예정 항목·로그만. 구현부터 배포까지 전부 남음 | 사용자 발화 "home-m4-api OCR task 만들어줘"(TheSecondBrain 하위 세션, 2026-11-20 14:1x) |

## 목표

TheSecondBrain(세컨드브레인) Phase 1a-S2 추출기가 부를 **이미지 OCR 엔드포인트**를 M4 에 만든다. 엔진은 M4 내장 Apple Vision(`VNRecognizeTextRequest`)이고, 이미 사용자 결정 D12=A(M4 Vision 전용 처리기)로 정해졌다.

- **계약 정본**: `TheSecondBrain/docs/phase0/p0-3-ocr-endpoint-contract.md` v1 — 요청·응답·오류·시간 제한·저장 금지·로그 규칙·완료 기준이 모두 여기 있다. 이 이력서는 요약이고, 충돌하면 계약서가 우선한다.
- 계약 §11 쟁점 8건은 2026-11-20 사용자 "쟁점은 권고안대로 진행해줘"로 모두 권고안으로 확정됐다. **다시 묻지 않는다.**

## 확정된 설계 (계약 §0·§2·§3·§11)

| 항목 | 결정 |
|---|---|
| 배치 | 이 저장소에 **OCR 전용 진입점**(예: `app/ocr_main.py` → `app.ocr_main:app`)을 두고 **별도 TLS 포트**로 띄운다. 인증·계량·오류 처리 모듈은 기존 것을 공유, 라우터는 OCR 하나. 기존 `:8000` 앱에는 OCR 라우트를 **등록하지 않는다** |
| 엔진 실행 | Swift 도우미를 **요청마다 argv 로 실행**(셸 없음), 이미지 바이트는 **표준 입력**으로 전달(디스크 임시 파일 없음). 원본: `TheSecondBrain/scripts/phase0/ocr-real-vision.swift` |
| 엔진 설정 | 실측과 같은 값 고정 — `accurate` · `ko-KR`,`en-US` · 언어 교정 끔 · 자동 감지 끔 · EXIF 방향 반영 |
| 전송 | TLS 1.2 이상, OCR 전용 서버 키·인증서(M4 brownjeon, 0600, 저장소 밖). 앱이 인증서를 고정. **키 서버(`_sbkms`) CA 재사용 금지**, mTLS 없음 |
| 외부 차단 | `:8000`·`api.미라클펭귄.com` 에 OCR 라우트 자체가 없음 + nginx `/v1/ocr/` 차단 + 라우트 출발 주소 허용 목록 |
| 인증 | 기존 `X-API-Key`. TheSecondBrain **OCR 전용 키 1개**. 키별 라우트 범위 기능은 만들지 않는다(남은 위험: 이 키로 `:8000` 의 다른 기능도 부를 수 있음 — 계약 §3-3 에 기록됨) |
| 입력 | `POST /v1/ocr/image`, `application/octet-stream` 원 바이트, 요청 1건 = 이미지 1장, 20MB · 긴 변 12,000px · 60MP 상한, JPEG/PNG/HEIC/WebP/TIFF(매직 바이트 판별). 상한 초과는 거부만 |
| 출력 | 줄별 `text`·`confidence`·`box`(정규화, 왼쪽 위 원점) + 엔진 지문 + `timing_ms`. 글자 없음은 200 + 빈 `lines` |
| 시간·동시성 | 처리 상한 20초, 동시 2, 대기열 대기 10초 — **초기값**(M4 실측 뒤 확정, 기획서 §344) |
| 저장·로그 | 처리기는 아무것도 저장하지 않는다. 인식 글자·이미지·파일명·좌표는 로그·계량·오류 바디 어디에도 남기지 않는다 |
| 키 서버 | 처리기는 키 서버 자격·DEK·봉투 메타를 받지도 갖지도 않는다(TheSecondBrain "M4 분리" 원칙) |

## 범위 (계약 §10)

0. OCR 전용 진입점 + 별도 TLS 포트 기동(워치독이 `:8000` 과 함께 관리) + OCR 전용 서버 키·인증서 생성
1. Swift 도우미(`tools/ocr-helper/` 등): 표준 입력 · 이미지 1장 출력 형식 · 종료 코드 고정(0/10/11/12/20) · 디코드 전 매직 바이트·픽셀 상한 검사 · 버전 문자열. 소스는 git, 실행 파일은 M4 에서 컴파일
2. 라우트 `app/routes/ocr.py`: 세마포어·대기열·처리 상한·프로세스 그룹 종료·출발 주소 검사·오류 식별자(계약 §5-3)·`Cache-Control: no-store`
3. 설정 `app/config.py`: 도우미 경로·sha256·상한값·동시성·허용 출발 주소
4. `/health/deep` 의 `ocr` 항목, 관리자 전용 자체 시험
5. 시험(도우미 대역): 크기·형식·픽셀 상한, 시간 초과 시 프로세스 그룹 종료, 동시성 포화 503, 오류 바디에 글자 없음, 로그·계량에 글자·좌표 없음(캡처 단언), 빈 결과 200
6. 문서: `docs/local-llm.md` 새 절, README 엔드포인트 표, CLAUDE.md 현재 상태
7. TheSecondBrain OCR 전용 키 발급 — 키 값은 사용자가 `.env` 로 옮긴다. AI 는 키 값을 출력·기록하지 않는다

**범위 아님**: 언어 추가, 이미지 축소·전처리, 여러 장 일괄, 스캔 PDF 렌더링(S2 이후), Claude 대체, 결과 저장, 키별 라우트 범위 기능, 기존 `:8000` 의 TLS 전환.

**필요 없는 것**: sudo, 새 OS 계정, LaunchDaemon, 키 서버 변경, M4 재부팅.

## 완료 기준 (계약 §10)

- [ ] 단위·통합 시험 통과(범위 5번 전부), 기존 시험 회귀 없음
- [ ] M4 실측: 공개 표본 13장을 **새 엔드포인트로** 읽어 문구 일치 **178/199 이상**·오류율 3.4% 이하, 장당 `total` 시간 기록
  - 정답: `TheSecondBrain/docs/phase0/fixtures/ocr-real/truth.json` · 채점기: `TheSecondBrain/scripts/phase0/ocr-real-score.py` · 이미지: 개발 기기 `~/secondbrain-dev/ocr-real/`(저장소 밖, sha256 은 `TheSecondBrain/docs/phase0/p0-3-ocr-real-notice.md`) · 기준 결과: `TheSecondBrain/docs/phase0/results/p0-3-ocr-real-score.json`
- [ ] 요청 처리 중·후 디스크에 이미지·결과 파일이 생기지 않음(도우미 실행 중 열린 파일 목록, 서비스 디렉터리 전후 비교)
- [ ] `~/home-m4-api-run`·`.env`·brownjeon 홈에 키 서버 워커 인증서·토큰이 없음(파일명·경로만, 내용·`.env` 값 열람 없음)
- [ ] 외부 `https://api.미라클펭귄.com/v1/ocr/image` 차단, 평문 `http://…:8000/v1/ocr/image` 는 404
- [ ] TLS: 고정 인증서로 검증 성공, 다른 인증서·평문 HTTP 는 실패, TLS 1.1 이하 거부
- [ ] 도우미 충돌 보고서 내용 1회 확인(글자·이미지가 남지 않는지)
- [ ] 독립 Reviewer·Tester PASS → 사용자 승인 → 배포, webhook 로그 `>>> OK sha=... port=8000`
- [ ] 인증서 만료 전 교체 절차를 이 이력서에 기록

## 사전 고지가 필요한 운영 변경 (실행 전 대상·명령·되돌리기를 따로 알린다)

| # | 변경 | 장비 | 영향 |
|---|---|---|---|
| 1 | `git push` = 운영 배포, `:8000` 재기동 + OCR TLS 포트 첫 기동 | M4 | 공유 게이트웨이 짧은 중단(임베딩·KB·다른 프로젝트), 실패 시 자동 롤백. 새 리슨 포트 1개 |
| 2 | 배포 스크립트에 Swift 도우미 컴파일·sha256 확인 단계 추가 | **Ubuntu** `/home/brownjeon/.local/webhook-deploy/deploy-home-m4-api.sh`(+ M4 실행 부분) | 배포 시간 +25초 이상, 컴파일 실패 시 롤백 경로 확인 필요 |
| 3 | 외부 nginx 에서 `/v1/ocr/` 차단 | nginx 호스트(위치 미확인) | 외부 경로에만 영향 |
| 4 | OCR 전용 API 키 발급 | M4 Redis(`apikey:*`) | 키 1개 추가 |
| 5 | 워치독(`~/ai-api-watchdog.sh`)이 OCR 진입점도 감시·재기동 | M4 cron | 오동작 시 `:8000` 감시에도 영향 — `.deploy.lock` 조율 유지 확인 |
| 6 | OCR 전용 TLS 서버 키·인증서 생성, 공개 인증서를 TheSecondBrain 앱 고정값으로 전달 | M4(brownjeon) · Ubuntu 앱 설정 | 인증서 만료 관리가 생김 |

## ⚠ 착수 전 확인 (2026-11-20 14:1x 이 이력서 작성 때 관측)

- **[확실] 저장소가 원격과 갈라져 있다**: `git status -sb` = `main...origin/main [다음 앞에: 2, 다음 뒤에: 4]`(마지막 fetch 기준). 이 상태에서 OCR 커밋을 push 하면 배포가 거부되거나 다른 변경과 섞인다. 착수 전에 Leader 가 원격 4커밋·로컬 2커밋의 내용을 확인하고 정리 방법을 사용자에게 알린다.
- **[확실] 커밋하지 않은 변경이 많다**: `docker-compose.yml`·`docs/local-llm.md`·`scripts/backup_qdrant.sh` 수정, `scripts/launchd/`·`docs/plans/`·`docs/verification/`·`docs/handovers/` 등 미추적, 역할 파일·Codex 미러·agent-vault(task-006·ACTIVE·roadmap·board) 수정. task-010~012(Codex) 산출물로 보인다 [가능성 높음]. **push = 운영 배포**이므로 OCR 배포에 이 변경들이 함께 실리지 않게 범위를 나눈다(같은 배포에 실린 다른 작업은 보고 양식에 적는다).
- **2026-11-20 14:3x 읽기 전용 대조 결과**(fetch 10:07 기준):
  - 원격에만 4개: `2e3209f`(11-18 08:13, task-010~012 인프라·문서 37파일) · `ddeb942`·`e59b9f9`·`1998c19`(11-01~02, 역할·Codex 미러). 로컬에만 2개: `fe35c4b`(역할 파일 종료 규칙, ISS-0002) · `2c13ed7`(CLAUDE.md LSN-0009) — 둘 다 문서뿐, push 안 됨.
  - 앱 코드(`app/`·`tests/`·`requirements.txt`·`docker-compose.yml`·`scripts/backup_qdrant.sh`·`docs/local-llm.md`)는 작업 트리 = origin/main. **원격과 다른 앱 코드는 없다.**
  - 미추적 41개 중 27개는 origin 과 바이트까지 같다(이 checkout 이 `2e3209f` 를 pull 하지 않아 생긴 사본). 4개(task-010·011·012 이력서, 2026-11-18 로그)는 **origin 쪽이 더 새 것**(08:06 commit/push 승인 기록이 추가됨). 10개는 원격에 없음(동기화 생성물·task-013 등).
  - origin 과 다른 추적 파일 23개는 역할 파일·Codex 미러·훅·CLAUDE.md·settings·roadmap/board/task-006 이력서 — 워크스페이스 동기화성 문서 변경.
  - 정리 순서(제안, 미실행): 원격과 같은 미추적 27개·낡은 4개를 비키고 → `git pull --rebase`(로컬 2커밋이 `ddeb942`·`1998c19` 와 역할 파일에서 충돌 가능) → 남은 문서 변경을 커밋 단위로 나눔. 그 뒤 push 는 문서뿐이어도 배포(게이트웨이 재기동)를 일으키므로 OCR 배포와 묶을지 사용자가 정한다.
- **✅ 2026-11-20 14:40 정리 완료(사용자 "정리 진행해줘")**: 작업 트리 백업(`/Users/brownjeon/backup/home-m4-api-cleanup-20261120/`, checkout 밖) → 원격과 같은 미추적 27개·원격이 더 새 4개를 백업으로 이동 → 원격과 같은 추적 파일 5개 되돌림(해시 일치 확인 뒤) → 커밋 `d983a28`(동기화 설정)·`b66f378`(vault 기록) → 원격 합치기 `ee8aab6`(충돌 2건: leader.toml=최신 생성본, board.md=원격본+task-013 줄). 결과 대조: 백업본 64개 중 59개 동일, 다른 5개는 의도(board·원격이 더 새 기록 4개). 이제 **원격보다 5커밋 앞, 뒤처짐 0, push 안 함**. 남은 미추적 3개(`.agents/skills` 심볼릭 링크 2·`roadmap.structure.json` TheAdmin 생성물)는 그대로 둠. 이 5커밋은 문서뿐이지만 push 하면 배포(게이트웨이 재기동)가 일어나므로 push 시점은 사용자 결정.
- [확실] ACTIVE 에 task-002(타임아웃 504)가 "배포 대기"로 남아 있다 — 실제로 이미 배포됐는지 착수 때 커밋 이력으로 확인.
- 미확인(계약 §12): Ubuntu → M4 실제 네트워크 경로, OCR TLS 포트로 쓸 미사용 포트 번호, nginx 위치·설정, 워치독 스크립트 구조(task-010 LaunchDaemon 이전 뒤 게이트웨이 감시 방식 포함), 요청마다 새 프로세스의 기동 비용, 표준 입력 전달로 바꾼 뒤 인식 결과 동일성.

## 관련 과거 이력

- [[task-001-deploy-automation-port-8000]] — push → Gitea webhook → Ubuntu 배포 스크립트 → M4 `~/home-m4-api-run`, cron 워치독·`.deploy.lock`. 운영 변경 1·2·5 의 기준
- [[task-010-m4-service-launchdaemon-migration]] — Ollama/Redis/Qdrant LaunchDaemon 이전. 워치독·서비스 감시 구조가 바뀌었을 수 있어 운영 변경 5 착수 전에 읽는다
- TheSecondBrain(다른 vault): `agent-vault/10-Flow/tasks/task-001-phase0-tech-survey.md`(P0-3 OCR 실측) · 기획서 실행 이력 exec-016·017(D12=A)·exec-018(OCR 계약 8건 결정)
- 적용 교훈: `/이슈기록 관련 배포 운영 보안` → **LSN-0003**(로컬에서 확인한 조치도 운영 코드에 배포되지 않았으면 끝난 것이 아니다 — 완료 판정은 배포·운영 실측 뒤)

## 메인 기록

- [2026-11-20 14:20][claude/TheSecondBrain 하위 세션] 이력서 작성. 계약 v1 §10 을 옮기고 착수 전 확인 사항(저장소 갈라짐·미커밋 변경)을 관측해 적었다. home-m4-api 소스·서비스는 바꾸지 않았고 M4·Ubuntu 에 접속하지 않았다. judge intake 미실행 — 착수 때 Leader 가 실행한다.

## Developer 기록

## Reviewer 기록

## QA 기록

## 최종 요약
