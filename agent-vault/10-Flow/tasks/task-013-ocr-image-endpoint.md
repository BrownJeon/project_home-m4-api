---
task_id: task-013
title: TheSecondBrain 용 OCR 전용 엔드포인트(Apple Vision, 별도 TLS 포트)
status: done
base_ref: 30af6d75bfa04d86e33062c07e533579a28c226f
risk_level: R2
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
  current_scope: "task-013 착수 — Leader(메인 세션 claude) 가 judge intake·설계·C1 → developer 구현(범위 0~6, 도우미 대역 시험) → reviewer → tester. 운영 변경 6건·M4 실측·push 는 각각 사용자 승인 뒤"
  last_event_id: exec-002
roadmap: linked
created: 2026-11-20
updated: 2026-11-20
---

# task-013 — TheSecondBrain 용 OCR 전용 엔드포인트

## 실행 도구·절차 이력

| 이벤트 ID | 시각(KST) | 사건 | 이전 → 현재 담당 / 절차 | 범위·남은 일 | 근거 |
|---|---|---|---|---|---|
| exec-001 | 2026-11-20 14:20 | task 이력서 작성(미착수) | 없음 → claude / claude_standard | 이력서·보드 Todo·로드맵 예정 항목·로그만. 구현부터 배포까지 전부 남음 | 사용자 발화 "home-m4-api OCR task 만들어줘"(TheSecondBrain 하위 세션, 2026-11-20 14:1x) |
| exec-002 | 2026-11-20 15:2x | 착수(주 작업 인수) | claude → claude / claude_standard | Leader 역할 = home-m4-api 로 옮긴 Claude 하위 세션(M2 개발 기기). judge intake·설계·C1 → 구현(범위 0~6) → reviewer → tester. 운영 변경 6건·M4 실측·push 는 각각 사용자 승인 뒤. 남은 일: 범위 7(키 발급)·운영 변경·실측·배포 | TheSecondBrain 메인 세션 위임 "home-m4-api 의 task-013 을 착수해줘"(2026-11-20, 사용자 지시 전달) |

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

- [x] 단위·통합 시험 통과(범위 5번 전부), 기존 시험 회귀 없음 — 726 통과·1 생략·실패 0(기준 631)
- [x] M4 실측: 공개 표본 13장을 **새 엔드포인트로** 읽어 문구 일치 **178/199 이상**·오류율 3.4% 이하, 장당 `total` 시간 기록
  - 정답: `TheSecondBrain/docs/phase0/fixtures/ocr-real/truth.json` · 채점기: `TheSecondBrain/scripts/phase0/ocr-real-score.py` · 이미지: 개발 기기 `~/secondbrain-dev/ocr-real/`(저장소 밖, sha256 은 `TheSecondBrain/docs/phase0/p0-3-ocr-real-notice.md`) · 기준 결과: `TheSecondBrain/docs/phase0/results/p0-3-ocr-real-score.json`
- [x] 요청 처리 중·후 디스크에 이미지·결과 파일이 생기지 않음(Metal 셰이더 캐시 색인 갱신은 관찰 기록)(도우미 실행 중 열린 파일 목록, 서비스 디렉터리 전후 비교)
- [x] `~/home-m4-api-run`·`.env`·brownjeon 홈에 키 서버 워커 인증서·토큰이 없음(파일명·경로만, 내용·`.env` 값 열람 없음)
- [x] (평문 404 ✅, nginx 차단 ✅ 2026-11-20 21:28) 외부 `https://api.미라클펭귄.com/v1/ocr/image` 차단, 평문 `http://…:8000/v1/ocr/image` 는 404
- [x] TLS: 고정 인증서로 검증 성공, 다른 인증서·평문 HTTP 는 실패, TLS 1.1 이하 거부
- [x] 도우미 충돌 보고서 내용 1회 확인(글자·이미지가 남지 않는지)
- [x] 독립 Reviewer·Tester PASS → 사용자 승인 → 배포, webhook 로그 `>>> OK sha=... port=8000`
- [x] 인증서 만료 전 교체 절차를 이 이력서에 기록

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

## 착수 확인 — 운영 미확인 항목 읽기 전용 실측 (2026-11-20 15:1x, Leader)

경로: M2 → `home_ubuntu` → M4 SSH(M2 → M4 직접 SSH 는 키 거부 — 이전 P0-3 실측과 같은 경로). 읽기 명령만 실행, 변경 없음, `.env` 값 열람 없음.

| 항목 | 결과 |
|---|---|
| 작업 기기 | [확실] 이 세션은 **M2 개발 기기**(`m2-develop-server`, macOS 26.4.1)다. M4 가 아니다 — 도우미 컴파일·Vision 단위 확인은 M2 에서 가능, 운영 실측은 M4 |
| Ubuntu → M4 경로 | [확실] Ubuntu(`home-dev-x600`)의 `ip route get 192.168.219.100` = `via 125.177.194.1 dev enp3s0 src 125.177.194.26`. M4 에서 본 SSH 출발 주소 `SSH_CLIENT=125.177.194.26` → **허용 출발 주소 = `125.177.194.26`(Ubuntu) + loopback** |
| 빈 포트 | [확실] M4 리슨: 8000·8200(Python) · 11434(ollama) · 6333/6334(qdrant, loopback) · 6379(redis, loopback). `8300`·`8210` 비어 있음(8210 = 키 서버 예정) → **OCR TLS 포트 8300 제안** |
| 워치독 | [확실] M4 crontab `* * * * * ~/ai-api-watchdog.sh`(git 미관리 복사본, 저장소 `scripts/ai-api-watchdog.sh` 와 별개). `:8000/health` 성공이면 즉시 `exit 0` → OCR 감시는 그 앞에 넣어야 함. M4 에 `flock` 없음 → `.deploy.lock.d` mkdir 락 경로 사용 |
| 배포 스크립트 | [확실] Ubuntu `~/.local/webhook-deploy/deploy-home-m4-api.sh` = `ssh brownjeon@M4 bash -s <<REMOTE` 로 fetch·`reset --hard`·`git clean -fdx -e .venv -e .env -e data -e logs …` → pip → 락 → 재기동·헬스 → 실패 시 이전 sha 롤백. 마지막 로그 `>>> OK sha=30af6d75… port=8000`(05:52:21 UTC = 14:52 KST) |
| nginx | [확실] Ubuntu 의 `/etc/nginx/sites-enabled/api.미라클펭귄.com.conf` 가 `location / { proxy_pass http://192.168.219.163:8000; }` — **M4 의 옛 IP(.163)** 를 가리킨다(현 M4 = .100). 외부 경로는 지금 M4 에 닿지 않을 가능성 [가능성 높음]. `compute.미라클펭귄.com` 설정 파일은 sites-enabled 에 없음. nginx 변경은 Ubuntu sudo 필요 → 사용자 실행 |
| 컴파일러·openssl | [확실] M4 macOS 26.3, `swiftc` 6.2.4(CommandLineTools), `/opt/homebrew/bin/openssl` 3.6.4(시스템 `/usr/bin/openssl` 은 LibreSSL 3.3.6) |
| `.env` | [확실] `~/home-m4-api-run/.env` → `/Users/brownjeon/services/home-m4-api/.env` 심볼릭 링크(값 열람 안 함) |
| 충돌 보고서 | `~/Library/Logs/DiagnosticReports` 에 `Retired` 등 존재(목록만) — 내용 확인은 완료 기준 항목에서 1회 |

## 판단 기록 (judge)

- [2026-11-20 15:2x] **intake** — 1차 실행은 요약 300자 초과로 `fallback: blocked_input`(규칙 엔진 R2·opus). 요약을 227자로 줄여 재실행: `engine=jev` · `task_type=feature` · `complexity=2.52` · `risk=R2`(R2-kw-auth·deploy) · `developer_model=opus` · `demo.level=none`(DM-no-ui) · `next=assign`. judge 역할 에이전트를 따로 띄우지 않고 Leader 가 같은 판정 도구(`../.claude/tools/jev-judge/judge.mjs`)를 직접 실행했다(판정값은 도구 출력 그대로). Codex 스위치 on, 한도 `null`(stale) → R2 만 개입 가능.
- [2026-11-20 15:4x] **C1 codex_gate** — `codex_required=true`, mode adversarial-review, focus security, budget_rule CX-limit-unknown-r2. Codex 호출 1/4 → 지적 3건 전부 채택(설계 절 "C1 지적 반영").
- [2026-11-20 16:2x] **C2 codex_gate** — Reviewer PASS-with-Minor(M5·L6) 직후. `codex_required=true`, mode adversarial-review, focus error_handling, `codex_calls_used=1`. Codex 호출 2/4 진행.

## 설계 (Leader, 계약 v1 구현안 — C1 대상)

**파일 배치**(기존 `:8000` 앱 `app/main.py` 는 바꾸지 않는다)

| 경로 | 내용 |
|---|---|
| `tools/ocr-helper/ocr-helper.swift` | 도우미. 표준 입력 전부 읽기(상한 20MB+1) → 매직 바이트(JPEG·PNG·HEIC/HEIF·WebP·TIFF) → `CGImageSourceCreateWithData` + 헤더 속성으로 픽셀 상한 검사(디코드 전) → `VNImageRequestHandler(data:orientation:)` · 실측 설정 그대로 → 줄 정렬(원본과 같은 midY 내림차순 ±0.01, minX) → `y=1−minY−h` 로 왼쪽 위 원점 변환 → JSON 표준 출력. 종료 코드 0/10/11/12/20, 표준 오류는 고정 코드 문자열만. `--version`, `--self-test`(CoreText 로 합성 글자를 그려 읽기, 결과는 일치 여부만) |
| `scripts/build-ocr-helper.sh` | M4·M2 에서 `swiftc -O` 컴파일 → 저장소 밖 `~/.local/share/home-m4-api/ocr-helper/ocr-helper-<소스sha12>` + `.sha256`, `current` 링크. 같은 소스면 재컴파일 생략(배포 시간 +25초는 소스 변경 때만) |
| `scripts/ocr-service.sh` | `start|stop|restart|check|ensure`. PID 파일로만 종료(cmdline 확인, ISS-0002), `ensure` 는 `.deploy.lock.d` 가 있으면 건너뜀. 비밀 아닌 운영 값(포트 8300·인증서 경로·도우미 경로/sha256·허용 출발 주소)을 환경 변수로 넘겨 기동: `python3.14 -m app.ocr_server`. 헬스는 `curl --cacert <공개 인증서> https://127.0.0.1:8300/health` |
| `scripts/ocr-tls-cert.sh` | OCR 전용 자체 서명 인증서 생성·교체(`/opt/homebrew/bin/openssl`, EC P-256, SAN `IP:192.168.219.100,IP:127.0.0.1`, 유효 825일). 키 0600·디렉터리 0700 `~/.config/home-m4-api-ocr-tls/`(저장소·`git clean` 범위 밖). 실행은 운영 변경 6 승인 뒤 |
| `app/ocr_server.py` | uvicorn 을 코드로 기동해 SSL 컨텍스트에 `minimum_version = TLSv1_2` 를 명시(파이썬 기본값에 기대지 않음). 인증서 없으면 기동 거부(평문으로 내려가지 않음) |
| `app/ocr_main.py` | OCR 전용 FastAPI 앱: `MeteringMiddleware`·`install_error_handlers` 공유, 라우터 = OCR + `GET /health`(인증 없음) + `GET /health/deep`(`redis`, `ocr:{helper_present, helper_version, helper_sha256_ok}`) + `POST /admin/ocr/self-test`(X-Admin-Token). CORS 없음, docs/openapi 끔 |
| `app/ocr.py` | 도우미 실행 모듈: 경로·sha256 검증(기동 시 + 파일 stat 변화 시 재해시), `asyncio.create_subprocess_exec`(셸 없음, `start_new_session=True`, 최소 env), `communicate(input=bytes)` + 처리 상한 → 초과 시 `os.killpg(SIGKILL)` 후 `wait`, 종료 코드 → 오류 식별자 매핑, 출력 JSON 검증(필드·범위·줄 수 상한 5,000) |
| `app/routes/ocr.py` | `POST /v1/ocr/image`: ① 출발 주소(`request.client.host`, XFF 무시) 403 → ② `require_api_key` → ③ `Content-Length` 필수·20MB(413)·`X-Request-Id` `^[A-Za-z0-9-]{26,36}$`(400) → ④ 본문 스트림 누적 상한 → ⑤ 매직 바이트 415 → ⑥ 세마포어 2, 대기 10초 초과 503 `ocr_busy`+`Retry-After` → ⑦ 도우미 → 응답(계약 §5-1, `timing_ms` queue/recognize/total). 모든 응답 `Cache-Control: no-store`. 요청당 로그 1줄(계약 §8 허용 필드만) |
| `app/config.py` | `ocr_*` 설정: 도우미 경로·sha256·본문 20MB·긴 변 12,000·60MP·처리 20초·동시 2·대기 10초·허용 출발 주소(기본 loopback 만, 운영 값은 `ocr-service.sh` 가 넘김) |
| `tests/test_ocr*.py` | 도우미 대역(파이썬 가짜 실행 파일)로 범위 5 전부 + `:8000` 앱에 `/v1/ocr/image` 없음(404) + TLS 최소 버전 + (M2 에서 실제 도우미 컴파일 시) Vision 실제 1장 |

**운영 연결 원칙**: 배포 스크립트·워치독은 각각 **한두 줄로 저장소의 `scripts/ocr-service.sh` 를 부르게만** 바꾼다(운영 변경 2·5). 로직은 git 에 두어 M4 로컬 복사본과의 어긋남을 줄인다. OCR 기동 실패는 `:8000` 을 롤백하지 않는다(공유 게이트웨이 우선) — 배포 로그에 `>>> OCR OK sha=… port=8300` 또는 `!!! OCR …` 를 따로 남기고 종료 코드를 실패로 한다.

**계약과 다르게 해석한 곳**: 계약 §8 의 "`/health/deep` 에 `ocr` 추가"는 `:8000` 이 아니라 **OCR 진입점의 `/health/deep`** 에 둔다 — `:8000` 앱은 OCR 을 모르는 구조(§2)라서. TheSecondBrain 쪽 문서 수정은 하지 않고 이 기록과 보고로 알린다.

### C1 지적 반영 (Leader, 2026-11-20 15:5x) — 3건 모두 설계에 채택

| # | 지적 | 판단 | 설계 반영 |
|---|---|---|---|
| 1 | [high] 세마포어가 본문 수신 뒤에만 잡혀 느린 대용량 업로드가 연결·메모리를 오래 점유 | 채택 | 처리 슬롯(동시 2, 대기 10초)을 **본문 읽기 전에** 잡고, 본문 수신 전체에 시간 상한(초기값 10초) → 초과 시 **408 `ocr_upload_timeout`**(계약 §5-3 에 없는 식별자 — 추가 사항으로 TheSecondBrain 에 알리고 앱 쪽은 "대기"로 다룰 것을 권고). uvicorn `limit_concurrency`(초기값 8)·짧은 `timeout_keep_alive` 로 동시 연결 자체도 묶는다. 본문 누적 상한 20MB 유지 |
| 2 | [medium] uvicorn 기본 `proxy_headers` + 상속된 `FORWARDED_ALLOW_IPS='*'` 면 위조 `X-Forwarded-For` 로 `request.client` 가 바뀜 | 채택 | `app/ocr_server.py` 에서 `proxy_headers=False`·`forwarded_allow_ips` 빈 값으로 **명시**(환경 변수 상속 무시). 위조 헤더로 허용 목록을 통과하지 못하는 시험 추가 |
| 3 | [medium] uvicorn 기본 접근 로그가 쿼리 포함 경로를 남김 | 채택 | `access_log=False`. 요청당 로그는 라우트의 1줄(계약 §8 허용 필드)만. 쿼리 문자열은 받지 않으며 로그·계량에 쓰지 않는다 |

## 관련 과거 이력

- [[task-001-deploy-automation-port-8000]] — push → Gitea webhook → Ubuntu 배포 스크립트 → M4 `~/home-m4-api-run`, cron 워치독·`.deploy.lock`. 운영 변경 1·2·5 의 기준
- [[task-010-m4-service-launchdaemon-migration]] — Ollama/Redis/Qdrant LaunchDaemon 이전. 워치독·서비스 감시 구조가 바뀌었을 수 있어 운영 변경 5 착수 전에 읽는다
- TheSecondBrain(다른 vault): `agent-vault/10-Flow/tasks/task-001-phase0-tech-survey.md`(P0-3 OCR 실측) · 기획서 실행 이력 exec-016·017(D12=A)·exec-018(OCR 계약 8건 결정)
- 적용 교훈: `/이슈기록 관련 배포 운영 보안` → **LSN-0003**(로컬에서 확인한 조치도 운영 코드에 배포되지 않았으면 끝난 것이 아니다 — 완료 판정은 배포·운영 실측 뒤)

## 메인 기록

- [2026-11-20 14:20][claude/TheSecondBrain 하위 세션] 이력서 작성. 계약 v1 §10 을 옮기고 착수 전 확인 사항(저장소 갈라짐·미커밋 변경)을 관측해 적었다. home-m4-api 소스·서비스는 바꾸지 않았고 M4·Ubuntu 에 접속하지 않았다. judge intake 미실행 — 착수 때 Leader 가 실행한다.

- [2026-11-20 16:5x][Leader] **기록 정정·결정 보충**(TheSecondBrain 세션 확인 요청 반영)
  - **C2 지적 3번 표기 정정**: Developer 16:46 기록의 "C2 채택분(지적 2·3·4·5)" 중 3번은 Codex 원래 지적(ensure 가 `.deploy.lock.d` 를 남김)을 고친 것이 **아니다** — Reviewer 판정대로 그 지적은 오탐이다. Leader 가 지시한 것은 Reviewer 판정문에 적힌 **잔여 틈 보강**(OCR 전용 잠금을 `mkdir` 한 직후 pid 를 쓰기 전에 SIGKILL 되면 빈 pid 잠금이 남는 경우, 오래된 빈 잠금을 mtime 기준으로 회수)이고, 실제로 `scripts/ocr-service.sh` 가 바뀌었다. 이 변경은 Reviewer 수정분 재검증(16:5x 지시) 범위에 "빈 pid 잠금 mtime 회수"로 들어가 있다.
  - **Reviewer MEDIUM-5(아무것도 보내지 않는 TCP 연결에 시간 제한 없음, `app/ocr_server.py`) = 수용(미수정)** — Leader 결정(16:3x developer 지시문 "고치지 않을 것"). 이유: ① 출발 주소 검사는 요청 단계라 연결 단계에서 막으려면 pf 등 OS 방화벽이 필요하고, 이는 sudo 운영 변경(이번 범위·"sudo 불필요" 조건 밖)이다 ② OCR 진입점은 `:8000` 과 별도 프로세스라 fd 가 고갈돼도 공유 게이트웨이는 영향받지 않는다 ③ 고갈되면 `/health` 연결이 실패해 `ensure` 가 2회 연속 실패 후 재기동하므로 자동 복구된다 ④ 노출 범위는 같은 LAN·라우터 경로의 기기다. **남은 위험**으로 최종 보고에 적는다: 같은 망의 기기 하나가 무요청 연결을 대량으로 열면 OCR 이 재기동 주기(약 2분) 동안 응답하지 못할 수 있다. 후속 선택지: M4 pf 허용 목록(p0-5 단계 2 와 함께) 또는 uvicorn 앞 연결 시간 제한 프록시.

- [2026-11-20 17:1x][Leader] **OCR TLS 인증서 만료 전 교체 절차**(완료 기준 항목, Reviewer L4·LOW-A 반영)
  1. 만료 확인: M4 `/opt/homebrew/bin/openssl x509 -in ~/.config/home-m4-api-ocr-tls/<공개 인증서> -noout -enddate`. 첫 발급이 825일(약 2029-02)이면 **만료 60일 전**에 시작한다.
  2. 새 키·인증서를 **임시 경로에 먼저** 만든다: `bash scripts/ocr-tls-cert.sh --rotate` 는 검증을 통과해야만 승격하고 구본을 날짜 붙여 보관한다. 단, 승격 직후에는 서버가 아직 옛 인증서로 떠 있고 `ensure` 의 헬스는 새 공개 인증서로 검증하므로 약 2분 안에 자동 재기동돼 새 인증서로 바뀐다(Reviewer LOW-A) → **앱 고정값을 먼저 바꿔 둔다**(3번).
  3. 순서(현재 스크립트 기준): `--rotate` 는 생성과 승격을 한 번에 하므로 "앱 고정값을 먼저" 바꿀 수 없다. 그래서 ① 사용자가 OCR 이 잠시 안 되는 시간대를 고른다 → ② M4 `--rotate` 직후 `ocr-service.sh restart` → ③ 새 **공개** 인증서만 Ubuntu 로 옮겨 앱 `OCR_TLS_PIN` 을 구+신 묶음으로 바꿔 앱 재기동 → ④ OCR 1건 성공 확인 → ⑤ 다음 교체 전에 묶음에서 구본 제거. ②~③ 사이 앱의 OCR 작업은 `CONFIG/TLS`(보류 + 관리자 알림)로 멈췄다가 재시도된다. 무중단 교체가 필요해지면 `ocr-tls-cert.sh` 에 "생성만 하고 승격은 나중"(`--stage`) 단계를 추가하는 후속 작업으로 다룬다. 키는 M4 밖으로 나가지 않는다.
  4. 되돌리기: 보관된 구본으로 이름을 되돌리고 `ocr-service.sh restart`. 앱 묶음에 구본이 남아 있는 동안은 양쪽 모두 검증된다.
  5. 운영 변경 6 실행 때 실제 파일명·만료일을 이 항목에 덧붙인다.

- [2026-11-20 17:2x][Leader] **구현·감사·시험 단계 종료 — 운영 단계 승인 대기.** Developer(2회) → Reviewer PASS-with-Minor → C2 Codex(incomplete, 지적 5건 참고 판정) → 수정 → Reviewer 재검증 PASS-with-Minor(REV-013-2) → Tester PASS. Leader 재실행 전체 pytest 726 통과·1 생략·실패 0. Tester Minor(Redis 장애 시 임의 키 요청이 JSON 아닌 평문 500)는 기존 `require_api_key` 공통 동작(`:8000` 과 같음)이라 이번 범위에서 수용, 남은 위험으로 보고. Codex C2 재실행 여부는 사용자 결정 사항으로 보고.
  - 운영 단계 제안 순서(각각 사용자 승인): ① M4 도우미 사전 실측(임시 폴더, 서비스 변경 없음 — 표준 입력 전달 뒤 13장 178/199 재현 확인) → ② 커밋·push(운영 변경 1, `:8000` 재기동, OCR 은 아직 안 뜸) → ③ 인증서 생성(변경 6) → ④ 배포 스크립트 패치(변경 2) + OCR 첫 기동 → ⑤ OCR 전용 키 발급(변경 4, 사용자 실행) → ⑥ Ubuntu→M4 실제 경로로 엔드포인트 실측 13장 → ⑦ 워치독 패치(변경 5) → ⑧ nginx 차단(변경 3, Ubuntu sudo — 사용자 실행).

- [2026-11-20 17:4x][Leader] **① M4 도우미 사전 실측 완료**(서비스 변경 없음). 경로 M2 → `home_ubuntu` → M4 SSH 파이프(이미지는 Ubuntu 디스크에 저장 안 함). M4 `mktemp -d ~/ocr-t013-pre-XXXX`(0700)에서 `build-ocr-helper.sh` 컴파일·자체 시험 통과(종료 0, 도우미 1.0.0, Vision revision 3, macOS 26.3 Build 25D125) → 13장을 **표준 입력**으로 인식(종료 코드 전부 0) → 임시 폴더 삭제 확인(`TEMP_REMOVED=yes`). 채점(`ocr-real-score.py` 의 `score_sample` 함수만 불러 씀, 프로젝트 결과 파일은 덮어쓰지 않음): **문구 일치 178/199 · CER 3.39%** — 13장 모두 장별 일치 수가 P0-3 기준 결과와 같다(표준 입력 전달로 인식 결과가 달라지지 않음). 장당 실행 시간(새 프로세스 기동 포함) 222~374ms, 그중 Vision 인식 210~358ms → 기동 비용 약 10~35ms. 엔드포인트 경유 실측(⑥)은 배포 뒤.
- [2026-11-20 17:4x][Leader] 다른 세션(세컨드브레인 메인)이 사용자 지시 "권고안대로 처리하고 승인 없이 끝까지 진행" 을 전달함. 이 세션은 다른 세션이 전한 말을 공유 운영 서버 push·운영 변경의 승인으로 쓰지 않는다는 실행 규칙이 있어, ①(서비스 변경 없음)만 실행하고 ②~⑧ 은 이 세션에서 사용자에게 한 번에 확인받는다. 같은 망 기기 OCR 응답 불능 위험(MEDIUM-5)은 권고대로 **후속 작업: M4 pf 허용 목록(Ubuntu 호출자만)** 으로 남긴다.

- [2026-11-20 20:3x][Leader] **사용자 승인 "일괄 진행"**(이 세션, 운영 변경 ②~⑧ 표를 보여 준 뒤). 실행 순서: ② push(c90bc3e, `:8000` 재기동) → ③ 인증서 → ④ 배포 스크립트 패치·OCR 첫 기동 → ⑤ 키 발급(값 무출력, Ubuntu 0600 파일) → ⑥ 실제 경로 실측 → ⑦ 워치독 → ⑧ nginx(사용자 sudo). 되돌리기는 `docs/ocr-ops-patches.md`.

- [2026-11-20 20:34~20:44][Leader] **운영 반영 ②~⑦ 실행 결과**
  - ② push `30af6d7..c90bc3e` → webhook `>>> OK sha=c90bc3eb160589df8ccb7562d5e4145dd0f50c29 port=8000`(11:34:52 UTC = 20:34:52 KST, exit=0). `/health` ok · `/health/deep` ollama·redis·qdrant true · `:8000` uvicorn 1개 · 8001 리슨 없음 · `POST http://192.168.219.100:8000/v1/ocr/image` = **404**. `/v1/chat` 1건·소비 프로젝트 확인은 키가 필요해 미실행(앱 코드 `:8000` 변경 없음).
  - ③ `scripts/ocr-tls-cert.sh` (M4) → `~/.config/home-m4-api-ocr-tls/ocr-server.{crt,key}`(디렉터리 0700·키 0600). CN=home-m4-api-ocr, SAN IP 192.168.219.100·127.0.0.1, **만료 2029-02-22 11:35:16 GMT**, SHA-256 지문 `40:1F:79:B1:94:17:A1:D8:C4:A3:67:83:2D:E8:9B:5F:01:A3:C3:E2:F6:B6:25:CD:98:5F:60:9F:68:17:43:94`.
  - ④ Ubuntu `deploy-home-m4-api.sh` 원본 대조 ①~⑤ 일치 → 백업 `deploy-home-m4-api.sh.bak-task013-20261120203553` → 73행 `>>> OK` 뒤에 OCR 조각 삽입(`docs/ocr-ops-patches.md` 그대로) → `bash -n` 통과. M4 에서 같은 명령으로 첫 기동: 도우미 `ocr-helper-73e76d083b61`(sha256 `ea684eaf…`) → `started pid=76901 port=8300` → `health=ok`. **다음 push 부터** 배포 로그에 `>>> OCR OK sha=… port=8300` 이 찍힌다(이번 배포에는 없음).
  - ⑤ OCR 전용 키: M4 에서 `.env` 의 관리자 토큰을 변수로만 읽어 `POST /admin/keys {"project":"thesecondbrain-ocr","allowed_collections":["ocr-only-no-kb"]}` → 응답 키를 **화면 출력 없이** Ubuntu `~/.config/thesecondbrain/ocr-api-key`(0600, 46바이트, 디렉터리 0700)로 바로 저장. KB 컬렉션 범위를 존재하지 않는 이름 하나로 묶어 KB 접근은 막았다(채팅·임베딩 등 다른 라우트 호출 가능성은 계약 §3-3 남은 위험 그대로). 계량 key_id `66dc50dc10be`(로그에서 관측). 공개 인증서는 Ubuntu `~/.config/thesecondbrain/ocr-server.crt`(지문 일치 확인).
  - ⑥ **실제 경로 실측**(Ubuntu `125.177.194.26` → `https://192.168.219.100:8300`, 공개 13장, Ubuntu 임시 폴더는 삭제 확인): 13장 모두 200 · **문구 일치 178/199 · CER 3.39%**(P0-3 기준과 장별 동일) · 서버 `timing_ms.total` 208~411ms(장별: S01 411 · S02 325 · S03 264 · S04 349 · S05 311 · S06 366 · S07 374 · S08 312 · S09 380 · S10 345 · S11 285 · S12 275 · S13 208), queue 0 · 클라이언트 왕복 214~423ms · 모든 응답 `Cache-Control: no-store` · 시스템 신뢰 저장소로는 검증 실패 · 평문 HTTP 실패 · Ubuntu 출발 주소가 허용 목록을 통과(설계 가정 확인). 서버 측 TLS 1.1(클라이언트 `SECLEVEL=0`) 핸드셰이크 실패 = 거부. OCR 로그(`~/ai-api-local-logs/ocr-{stdout,stderr}.log`)에 정답 문구 0건, 요청 로그는 계약 §8 허용 필드만.
  - ⑥ **디스크·열린 파일 관찰**: 요청 중 도우미 자식 프로세스의 일반 파일을 50ms 간격 836회 표본 — 도우미 실행 파일·ICU 데이터·로깅 설정·analytics 허용 목록·**Metal GPU 셰이더 캐시**(`$DARWIN_USER_CACHE_DIR/com.apple.metal/*/{functions,libraries}.{data,list}`)뿐, 이미지·결과 파일 없음. 감시 폴더(`~/home-m4-api-run`·`~/.local/share/home-m4-api`·`~/Library/Caches`·사용자 임시 폴더·`/tmp`·DiagnosticReports) 전후 비교 새 파일 0. 단 Metal 셰이더 캐시 색인 `functions.list`·`libraries.list` 수정 시각이 요청 중(20:38:29) 갱신됨 — GPU 셰이더 컴파일 캐시로 이미지 파생물이 아니라고 본다 [가능성 높음, 내용은 열람 안 함]. 같은 폴더는 Ollama 등 다른 Metal 사용자도 이전부터 갱신하던 곳(16:00·17:29 갱신 흔적).
  - ⑥ **충돌 보고서 1회 확인**: 임시 폴더에서 도우미에 공개 표본 1장을 주고 `kill -SEGV` → `/Library/Logs/DiagnosticReports/ocr-helper-73e76d083b61-2026-11-20-204004.ips`(33,328바이트, EXC_CRASH SIGSEGV, 생성까지 수 초 지연). 정답 문구 0건 · JPEG 시작 바이트 0건 · EXIF(`iPhone`) 0건, 항목은 스택·코드 서명·VM 요약·명령어 바이트 등. 확인 뒤 보고서·임시 폴더 삭제.
  - **키 서버 자격 부재**: `~/home-m4-api-run`(.venv·.git 제외)·`~/.config`·`~/.local/share/home-m4-api`·`~/services/home-m4-api` 에서 sbkms·openbao·kms·worker pem·client crt/key 파일명 0개, 홈 최상위 관련 이름 0개, `.env` 의 BAO·VAULT·SBKMS·KMS·OPENBAO 접두 키 **이름** 0개(값 열람 없음).
  - ⑦ M4 `~/ai-api-watchdog.sh` 대조(기준 4곳 각 1회) → 백업 `ai-api-watchdog.sh.bak-task013-20261120204116` → 패치(`:8000` 판정·복구 뒤 `ocr_ensure` 백그라운드) → `bash -n` 통과. **복구 실측**: 20:41:28 `ocr-service.sh stop` → 20:42:01 워치독 tick 이 `server process not running … restarting` → 20:42:02 `started pid=78179` → `health=ok`(약 34초). `:8000` 계속 정상.
  - 실행 중 실수 1건: 충돌 시험 첫 시도에서 이미지 바이트가 원격 `bash -s` 입력으로 섞여 들어가 1행 문법 오류로 원격 셸이 즉시 종료(명령 실행 없음, 남은 임시 폴더 없음 확인). 이후 전송과 실행을 분리.
  - ⑧ nginx `/v1/ocr/` 차단: Ubuntu sudo 필요 → **사용자 실행 대기**. 외부 `https://api.미라클펭귄.com/v1/ocr/image` 는 지금도 10초 시간 초과(nginx 가 M4 옛 IP `192.168.219.163:8000` 로 프록시 — task-013 과 별개의 기존 문제).
  - 후속 작업(권고): M4 pf 허용 목록(Ubuntu 호출자만, MEDIUM-5 대응) · nginx `api.` 프록시 대상 IP 정정(.163 → .100, 외부 게이트웨이 경로 복구 여부는 사용자 결정) · 무중단 인증서 교체(`--stage`).

- [2026-11-20 21:15][Leader] **기록 커밋 push 배포**(사용자 "push 진행", 이 세션) — `c90bc3e..674f888`. webhook 로그 같은 sha 로 `>>> OK sha=674f8886418592f614d74f1906f82bf477e44050 port=8000`(1182행) → 도우미 소스 동일이라 재컴파일 생략·자체 시험 pass(2/2) → `ocr-service.sh restart`(stopped pid=78179 → started pid=79415) → `>>> OCR OK sha=674f8886… port=8300`(1236행), END exit=0(12:15:12 UTC). **배포 스크립트 OCR 단계 첫 실동작 확인**. 배포 뒤 `:8000` `/health` ok·`/health/deep` 3종 true·uvicorn 1개·8001 없음, Ubuntu→`:8300` `/health` ok·`/health/deep` `{"redis":true,"ocr":{"helper_present":true,"helper_version":"1.0.0","helper_sha256_ok":true}}`.
- [2026-11-20 20:5x][Leader] ⑧ nginx 첫 실행 시도는 반영되지 않았다(백업·차단 줄 없음, 외부 호출 10초 504 그대로) — 단계별 명령으로 사용자 재실행 대기.

- [2026-11-20 21:3x][Leader] ⑧ nginx 반영 확인: 사용자가 Ubuntu 에서 백업(`api.미라클펭귄.com.conf.bak-task013-20261120212846`) → 10행에 `location ^~ /v1/ocr/ { return 404; }` 삽입 → `nginx -t` ok → reload. 외부 `POST https://api.미라클펭귄.com/v1/ocr/image` **404(0.07초)**, `GET /v1/ocr/x` 404(0.02초) — 반영 전 10초 504 에서 바뀜. `/v1/OCR/image`(대문자)는 nginx 규칙 밖이라 백엔드로 가 504(옛 IP 프록시) — `:8000` 에는 OCR 경로가 없어 닿더라도 404. **task-013 완료.**

## Developer 기록

- [16:12][developer/claude Opus] **범위 0~6 구현 완료 — Reviewer 대기.** 운영 변경·M4 접속·인증서 실제 생성·키 발급·commit·push·`.env` 열람 없음. 작업 기기 M2.
  - **새 파일(11)**: `tools/ocr-helper/ocr-helper.swift` · `scripts/build-ocr-helper.sh` · `scripts/ocr-service.sh` · `scripts/ocr-tls-cert.sh` · `app/ocr.py` · `app/ocr_main.py` · `app/ocr_server.py` · `app/routes/ocr.py` · `tests/test_ocr.py`(69) · `tests/test_ocr_server.py`(3) · `tests/test_ocr_real_helper.py`(3)
  - **수정(4)**: `app/config.py`(`ocr_*` 설정만 추가, 기존 기본값 불변) · `docs/local-llm.md`(§12 + 변경 이력) · `README.md`(OCR 진입점 표) · `CLAUDE.md`(현재 미해결 1줄). `app/main.py`·기존 라우트 수정 없음.
  - **실행한 검사(실제 결과)**: 전체 `pytest` **706 passed · 1 skipped**(기준선 631·1 → 새 시험 75, 회귀 0) · OCR 시험 3파일 75 passed · `py_compile` 새/수정 파이썬 8개 통과 · 셸 3개 `bash -n` 통과(shellcheck·ruff 는 이 기기에 없음 — 미실행) · 사용하지 않는 import 점검(ast) 0건.
  - **실제 도우미·Vision(M2, macOS 26.4.1, swiftc 6.3.2)**: `build-ocr-helper.sh --self-test` 를 scratchpad 경로로 실행 → 컴파일 14초, `--version`=1.0.0, 자체 시험 pass(2/2 일치, revision 3, recognize 483ms). 같은 소스 재호출은 컴파일 생략 확인. 엔드포인트 경유 합성 PNG("HELLO 47" 블록 글꼴) → 200, 1줄 `HELLD47`(블록 글꼴 O→D, 언어 교정 끔 — 시험은 HELL·47 만 단언), recognize 378ms. 빈 이미지 → 200 `NO_TEXT`. 유효 압축 폭탄 PNG(8000×8000=64MP, 76KB) → 도우미 종료 12, 10ms(디코드 전 거부). 몸통 없는 JPEG → 10. GIF → 11.
  - **TLS(M2)**: `ocr-tls-cert.sh` 를 scratchpad 경로로 실행 → EC P-256·SAN 2개·CA:FALSE·serverAuth, 디렉터리 0700·키 0600, 재실행 시 덮어쓰지 않음(종료 3). 시험 서버(uvicorn 실제 기동)에서 고정 인증서 TLS1.2/1.3 성공·시스템 신뢰 저장소 실패·TLS1.1 이하 실패·평문 HTTP 실패·`server` 헤더 없음·`no-store` 확인.
  - **`ocr-service.sh`(M2 scratchpad, 임시 포트)**: start·중복 start·check·stop·`.deploy.lock.d` 있을 때 ensure 건너뜀·없을 때 재기동·restart 를 실행, 모두 PID 파일 기준 종료, 끝난 뒤 포트 비어 있음 확인(띄운 프로세스 3개 모두 PID 로 종료). 로그에 접근 로그 줄 없음.
  - **계약과 다르게 한 곳**: ① 오류 식별자 2개 추가 — `408 ocr_upload_timeout`(C1-1), `403 ocr_forbidden_origin`(출발 주소). 앱 쪽 권고: 408=대기, 403=`CONFIG/FORBIDDEN_ORIGIN` ② `/health/deep` 의 `ocr` 는 OCR 진입점에 둠(설계 절과 같음) ③ `X-Request-Id` 는 **필수**(없으면 400) ④ 도우미가 box 를 0~1 로 자른다(가장자리 미세 초과 때문에 500 이 나지 않게) ⑤ 도우미 자기 시한 `--max-seconds`(서버 상한+5초)·SIGALRM 추가 ⑥ 픽셀 상한 검사를 ImageIO 몸통 상태 검사보다 먼저(유효 폭탄은 12, 몸통이 잘린 거대 헤더는 ImageIO 가 속성을 안 줘 10) ⑦ 도우미 sha256 설정이 비어 있으면 503(검증 없는 실행 거부).
  - **Reviewer 가 볼 high_risk 지점**: (a) `app/ocr.py run_process` — 시간 초과·취소 때 `os.killpg(pid, SIGKILL)` 후 회수. 정상 종료 뒤에는 그룹을 죽이지 않는다(리더 회수 뒤 pgid 재사용 경쟁을 피하려고 — 정상 종료 후 자식이 표준 출력을 쥐고 남으면 시간 초과 경로로 그룹 종료됨, 파이프를 놓고 남는 자식은 남을 수 있음: 실제 도우미는 자식을 만들지 않음) (b) sha 확인과 exec 사이 교체 경쟁은 못 막음(0700 디렉터리로 완화) (c) `routes/ocr.py` 슬롯을 본문 읽기 전에 잡고 `finally` 에서 반환 — 408·413·415·도우미 오류 모든 경로 (d) `ocr_main.NoStoreMiddleware` 가 FastAPI 바깥이라 미처리 500 에도 붙음. uvicorn 이 앱 밖에서 내는 503(limit_concurrency)·400 에는 안 붙음 (e) 도우미 최소 환경 변수에 `HOME`·`TMPDIR` 은 넘김(Vision 캐시용, 비밀 아님) (f) `ocr_server` 는 `.env` 를 그대로 읽음(ADMIN_TOKEN·REDIS_URL 필요) — 도우미에는 전달되지 않음.
  - **미검증**: M4(macOS 26.3·swiftc 6.2.4) 컴파일·동작 · 공개 표본 13장 재평가(178/199) · 표준 입력 전달 뒤 결과 동일성 · 요청 중 디스크 무기록(열린 파일 목록) · 충돌 보고서 내용 · 실제 Redis 연동(M2 에 Redis 없음 — 시험은 fakeredis) · Ubuntu→M4 실제 TLS 경로·Node 클라이언트의 자체 서명(CA:FALSE) 고정 검증 · 운영 배포 스크립트·워치독 연결.
  - **운영 변경 2 제안 diff(텍스트만, 미적용)** — Ubuntu `~/.local/webhook-deploy/deploy-home-m4-api.sh` 의 `ssh … bash -s <<REMOTE` 안, **`:8000` 헬스 성공(`>>> OK sha=… port=8000`) 직후**, 락 해제 전:
    ```bash
    # task-013: OCR 전용 진입점(:8300). 실패해도 :8000 은 롤백하지 않는다(공유 게이트웨이 우선).
    if [ -f "$DIR/scripts/ocr-service.sh" ]; then
      if bash "$DIR/scripts/build-ocr-helper.sh" && bash "$DIR/scripts/ocr-service.sh" restart; then
        echo ">>> OCR OK sha=$(git -C "$DIR" rev-parse HEAD) port=8300"
      else
        echo "!!! OCR FAILED sha=$(git -C "$DIR" rev-parse HEAD) port=8300 (gateway :8000 kept)"; OCR_FAILED=1
      fi
    fi
    # … 스크립트 끝: exit "${OCR_FAILED:-0}"   (OCR 실패를 배포 실패로 표시하되 :8000 롤백 경로는 타지 않게)
    ```
    `:8000` 롤백 경로에서는 OCR 단계를 부르지 않는다(첫 배포 이전 sha 에는 스크립트가 없음). 소스가 같으면 컴파일 생략이라 평소 배포 시간 증가는 `restart` 의 graceful 대기뿐.
  - **운영 변경 5 제안 diff(텍스트만, 미적용)** — M4 `~/ai-api-watchdog.sh`, `log()` 정의 바로 뒤·`:8000` `curl …/health` 줄 **앞**(그 줄이 정상일 때 바로 `exit 0` 하므로):
    ```bash
    # task-013: OCR 전용 진입점 감시. 배포 중(.deploy.lock.d)이면 건너뛰고, 인증서가 아직 없으면 아무것도 안 한다.
    if [ -f "$DIR/scripts/ocr-service.sh" ]; then
      bash "$DIR/scripts/ocr-service.sh" ensure || log "ocr ensure failed (see ~/ai-api-local-logs/ocr-stderr.log)"
    fi
    ```
    ensure 는 헬스 실패 때만 `$DIR/.deploy.lock.d` 를 잡고 재기동한 뒤 놓는다 — 이어지는 `:8000` 감시의 락과 겹치지 않는다.
- [16:46][developer/claude Opus] **Reviewer 지적(M1·M2·M3·M4·L1·L2·L5) + C2 Codex 채택분(지적 2·3·4·5) 수정 완료 — Reviewer 재검증 대기.** 운영 파일·M4/Ubuntu 접속·인증서 실제 생성·키 발급·commit·push·`.env` 열람 없음. 작업 기기 M2.
  - **M1** `scripts/ocr-service.sh start`: 기동 전 `lsof -nP -iTCP:<port> -sTCP:LISTEN -t` 로 리슨 PID 확인 → 명령줄 `-m app.ocr_server` **이고 작업 디렉터리가 `$DIR`** 이면 PID 파일 복구 후 stop 경로로 정리, 그 밖(다른 프로세스·다른 디렉터리의 ocr_server)이면 아무것도 죽이지 않고 실패. 기동 성공 = 새 PID 생존 → 그 PID 가 포트 리슨 → `/health` 200 순서(옛 서버 헬스에 속지 않음). 실패 시 새 PID 를 stop. lsof 는 cron PATH 에 없어 `/usr/sbin/lsof` 절대 경로.
  - **M2** `ensure`: `alive()`(=`curl -sS --max-time 3 --cacert`, `-f` 없음)로 HTTP 응답이 오면 상태 코드 무관 살아 있음(503 포화 포함). 연결 거부·TLS 실패·시간 초과만 다운. 다운이 **연속 2회**(`$STATE_DIR/ocr-ensure.failures`)이거나 서버 프로세스가 없을 때만 재기동. `start`·`check` 는 기존 엄격 헬스(200) 유지.
  - **M3**(스크립트 쪽): ensure 가 `:8000` 의 `.deploy.lock.d` 를 **잡지 않고 보기만** 하도록 바꿈 — 대신 OCR 전용 잠금 `$STATE_DIR/ocr-service.lock.d`(보유 PID 기록, 죽은 보유자 회수)로 start·stop·restart·ensure 를 직렬화(배포 restart 는 최대 70초 대기). 이유: ensure 가 `.deploy.lock.d` 를 쥔 채 최대 50초 재기동하면 다음 분 `:8000` 워치독이 "배포 중"으로 오인해 건너뛴다. ensure 자기 시한 `OCR_ENSURE_MAX_SECONDS`(기본 55초, 스크립트 내부 타이머 → TERM → 잠금 해제·종료 124) — GNU timeout 불필요.
  - **M3·M4 제안 diff**: [`docs/ocr-ops-patches.md`](../../../docs/ocr-ops-patches.md)(새 파일)에 운영 변경 2·5 각각 "적용 전 원본 대조(grep 명령)·백업·diff·적용 후 확인·되돌리기". 변경 2 = 따옴표 here-doc 전제, `>>> OK sha=… port=8000` 뒤·else 밖, 실패 시 `:8000` 롤백 없이 `!!! OCR FAILED …` + `exit 1`, 성공 `>>> OCR OK sha=<sha> port=8300`, 조각 안 변수는 자체 정의(`OCR_RUN_DIR="$HOME/home-m4-api-run"`). 변경 5 = `:8000` 정상 분기 `exit 0` 앞 + 재기동 분기 끝(`:8000` mkdir 잠금을 먼저 놓은 뒤)에서 `nohup … ensure … &`(백그라운드, `200>&-`) — 워치독 종료 시간·코드 영향 없음. 이 문서의 이전 제안 diff(16:12 기록)는 이 문서로 대체된다. **두 운영 파일은 직접 읽지 않았다**(Leader 확인 사실 + 저장소 워치독 사본 기준) — 문서에 대조 조건을 적었다.
  - **L1** `/health/deep` 에 `require_allowed_origin`(허용 밖 403 `ocr_forbidden_origin`, Redis ping 안 함). `/health` 는 그대로.
  - **L2** `_is_number` 가 `OverflowError` 를 거짓으로, `json.loads(parse_constant=…)` 로 `NaN`·`Infinity` 토큰 거부, 출력 검증 예외 묶음에 `OverflowError`·`RecursionError` 추가(→ 500 `ocr_engine_error`, 트레이스백 없음).
  - **L5** `app/ocr.py run_process`: `communicate` 대신 표준 입력 쓰기 태스크 + 표준 출력 64KB 단위 읽기를 동시에. 읽는 중 8MB(`MAX_HELPER_OUTPUT_BYTES`, 32MB→8MB)를 넘으면 그룹 SIGKILL·회수 + 500 `ocr_engine_error`. **표준 오류는 기존대로 DEVNULL**(파이프를 아예 열지 않음 = 읽는 양 0·교착 불가) — 지시의 "4KB 만 읽고 버림"보다 강한 형태라 바꾸지 않았다.
  - **C2-4(채택)** `scripts/ocr-tls-cert.sh --rotate`: 같은 디렉터리 임시 경로(0600)에 생성 → openssl 검증(키·인증서 공개 키 일치, SAN 항목 전부, `-checkend 86400`) → 구본 **복사** 보관(`*.STAMP`) → rename 승격(두 번째 rename 실패 시 키를 보관본으로 복원). 어느 단계 실패든 구본 그대로.
  - **C2-5(채택)** `scripts/build-ocr-helper.sh`: `--version`·**자체 시험을 `current` 교체 앞에서 항상 실행**, 실패하면 링크 그대로 비정상 종료. `--self-test` 인자는 호환용으로 받기만 한다(배포 diff 는 인자 없이 호출해도 자체 시험이 돈다).
  - **C2-2(부분 채택, 구현)** `app/routes/ocr.py`: 도우미 실행과 `request.receive()` 끊김 감시를 경합 → 끊기면 도우미 태스크 취소(run_process 취소 경로가 그룹 SIGKILL) → 슬롯 즉시 반환, 로그 `status=499 error=ocr_client_disconnected`(계약 식별자 아님, 받을 클라이언트 없음). 본문을 다 읽은 뒤의 receive 는 끊김·응답 완료 때만 돌아온다(uvicorn·httpx·TestClient 동일)는 전제.
  - **C2-3(보강)** OCR 잠금이 pid 없이 120초(`OCR_EMPTY_LOCK_MAX_AGE_SECONDS`)보다 오래되면 회수. 남은 틈: 죽은 보유자 회수 두 개가 동시에 돌면 새 잠금을 지울 수 있는 경쟁(강제 종료 잔존 잠금 + 동시 실행일 때만) — 수용.
  - **문서**: `docs/local-llm.md` §12.1·12.4·12.5·12.6 의 낡은 서술 4곳을 사실대로 맞춤(ensure·잠금·/health/deep·출력 상한·끊김·교체 순서·패치 문서 링크). README·CLAUDE.md 는 변경 없음.
  - **실행한 검사(실제 결과)**: 전체 `pytest -q -p no:cacheprovider` **726 passed · 1 skipped**(rc 0, 기준선 706·1 → +20, 회귀 0; 요약 줄이 안 나와 진행 표시 727칸 중 `s` 1로 셈) · OCR 시험 `test_ocr.py` 84 · `test_ocr_server.py` 8 통과 · 수정 파이썬 6개 `py_compile`·셸 3개 `bash -n` 통과(shellcheck·ruff 미설치 — 미실행).
  - **새 pytest(20)**: L1 1 · L2 2(도우미 HUGEINT·NaN 토큰 경로) + 6(단위) · 깊은 중첩 1 · L5 4(출력 폭주가 15초 상한 전에 끊기고 도우미 소멸·슬롯 복구 / 입력 6MB·출력 먼저 1MB·표준 오류 5MB 교착 없음 / 상한 초과 예외 / 입력 안 읽고 끝난 도우미 정상) · 끊김 1(원시 ASGI, 자식까지 소멸·동시 1 슬롯 복구·499 로그·글자 없음) · 교체 3(성공·생성 실패·검증 실패 시 디렉터리 바이트 동일) · 빌드 2(가짜 swiftc, 자체 시험 실패 시 링크 유지/성공 시 교체).
  - **셸 시나리오 시험(scratchpad `m1m2/run.sh`, 임시 포트 18531, 실제 `app.ocr_server` 사본 + 가짜 TLS 서버)**: **30 PASS · 0 FAIL**(2회 실행). M1: PID 파일 없는 옛 서버 → 복구·정리 후 새 PID 리슨 / 다른 디렉터리 ocr_server·관계없는 리스너 → 실패·상대 프로세스 유지·PID 파일 미작성. M2: 503 → 재기동 없음 / 무응답 1회 → 대기·2회 → 재기동 / 배포 잠금 → 건너뜀·카운터 유지 / 프로세스 없음 → 즉시 재기동. M3: 살아 있는 보유자 → ensure 건너뜀·restart 대기 후 실패(서버 무사) / 죽은 보유자·오래된 빈 잠금 회수 / ensure 가 `.deploy.lock.d` 를 만들지 않음 / 시한 2초 → 3초에 종료 124·잠금 해제·타이머 잔여 0. 끝난 뒤 포트 비어 있음, 띄운 프로세스는 모두 PID 로 종료. (첫 실행은 하네스의 명령 치환이 백그라운드 서브셸 파이프에 걸려 멈춰, 띄운 PID 3개를 PID 로 종료하고 하네스만 고쳐 재실행 — 대상 스크립트 결함 아님.)
  - **미검증**: M4(macOS 26.3·swiftc 6.2.4)에서 새 스크립트 실행 · 운영 배포 스크립트·워치독의 실제 구조 대조(문서의 대조 단계로 넘김) · 실제 uvicorn 위에서 처리 중 끊김(시험은 ASGI 직접 호출 — uvicorn 의 receive 동작은 소스 규칙 기준 [가능성 높음]) · `limit_concurrency` 503 을 실제 서버에서 유발한 확인(가짜 서버의 503 으로 대체) · M5·L3·L4·L6 은 지시대로 미수정.

## Reviewer 기록

- [16:30] **REV-013-1 판정: PASS-with-Minor (CONDITIONAL_PASS)** — Critical 0 · High 0 · Medium 5 · Low 6. 코드 수정 없음(Read 전용 감사 + 시험 실행). 범위: base_ref 30af6d7 이후 이 task 의 새 파일 11 + 수정 4 (`.codex/`·`.agents/`·roadmap 은 범위 밖). `app/main.py` 변경 없음·`:8000` 에 OCR 라우트 없음 확인(grep 0건).
  - **직접 실행한 검증**: OCR 시험 3파일 `75 passed`(22초) · 실제 uvicorn(`app.ocr_server`, 포트 18443, scratchpad 인증서)을 띄워 확인 — `FORWARDED_ALLOW_IPS='*'` 상속 + 위조 `X-Forwarded-For` 로도 403 `ocr_forbidden_origin`, `Cache-Control: no-store` 전 응답, `/docs` 404, TLS 1.1 거부, 관리자 자체 시험 무토큰 403, `server` 헤더 없음, 요청 로그에 접근 로그 줄 없음(허용 필드만). 띄운 서버는 PID 로만 종료.
  - **Node 고정 검증 [확실]**: `ocr-tls-cert.sh` 가 만든 인증서(EC P-256, `CA:FALSE`, SAN `IP:192.168.219.100,IP:127.0.0.1`, serverAuth, 825일)를 Node v22.22.0 `https`/`ca: <그 인증서>` 로 고정했을 때 **검증 성공**(200), `ca` 없이는 `DEPTH_ZERO_SELF_SIGNED_CERT`. 자체 서명 leaf 가 `CA:FALSE` 여도 신뢰 앵커로 받아들여진다. (undici 는 이 기기에 없어 `https` 로만 확인 — undici 도 같은 `tls.connect` 경로 [가능성 높음])
  - **의도 검증(계약 §4·§5·§6·§7·§8)**: 요청 검사 순서(출발 주소 → 인증 → Request-Id/Content-Length/크기 → 슬롯 → 본문 → 매직 바이트 → 도우미), 오류 식별자·HTTP 상태 표, 응답 필드, 상한, no-store, 저장 없음(표준 입력만, 임시 파일 없음), 로그 허용 필드 모두 충족 [확실 — 코드 직접 확인]. **계약과 다르게 한 3곳(+1) 판단**: ① 408 `ocr_upload_timeout` 타당(C1-1 채택 결과, 앱은 "대기"로 다루도록 계약서 갱신 필요) ② 403 `ocr_forbidden_origin` 타당(계약 §5-3 이 이미 403 을 CONFIG 로 둠, 식별자만 추가) ③ `X-Request-Id` 필수 타당(앱은 항상 보내고, 없는 요청은 로그 상관관계가 끊김) ④ sha256 설정 빈 값이면 503 타당(검증 없는 실행 거부) — 모두 TheSecondBrain 계약서 §5-3·§4 에 반영 요청.
  - **지적**
    - [MEDIUM-1] `scripts/ocr-service.sh:93-103` `start` — 헬스 확인이 PID 가 살아 있는지 확인(`kill -0`)보다 **먼저**라, PID 파일이 없는데 같은 포트에 옛 서버가 떠 있으면(상태 디렉터리 삭제·수동 기동 서버) 새 프로세스는 바인드 실패로 죽는데도 옛 서버의 `/health` 가 성공해 `started pid=<죽은 PID>` 로 성공 처리된다. 이후 `stop` 은 PID 가 죽어 있어 아무것도 안 하고 **옛 코드 서버가 계속 남는다**(배포 `restart` 가 성공으로 보이지만 새 코드가 안 올라감). 수정 제안: 헬스 성공 전에 `kill -0 "$pid"` 를 먼저 확인하고, 시작 전 `lsof -iTCP:$PORT -sTCP:LISTEN` 같은 점유 검사(PID 로만 종료, 점유 중이면 실패 보고).
    - [MEDIUM-2] `scripts/ocr-service.sh:ensure`(+ 운영 변경 5) — `health` 는 `curl -f` 라 uvicorn 의 `limit_concurrency` 초과 503 도 실패로 본다. `/health` 는 요청 수 제한을 받으므로 동시 진행 요청이 8개(처리 2 + 슬롯 대기 최대 6)가 넘는 순간 헬스가 실패해 워치독이 **처리 중인 서버를 stop(최대 35초 대기 후 KILL)** 한다. 단일 사용자 앱이라 드물지만 부하·악의 시 재기동 루프. 수정 제안: 연결 실패/TLS 실패만 "죽음"으로 보고 HTTP 503 은 "살아 있음(포화)"으로 취급하거나 연속 N회(예 3분) 실패 때만 재기동.
    - [MEDIUM-3] **운영 변경 5 제안 diff 의 위치** — `ensure` 를 `:8000` 헬스 **앞**에 두면 매분 최대 5초(curl 시간 초과) + 재기동 시 최대 약 50초(stop 35 + start 15) 동안 `:8000` 감시가 지연되고, cron 이 겹쳐 워치독이 둘씩 돌 수 있다. 공유 게이트웨이 복구가 OCR 때문에 늦어진다. 수정 제안: `:8000` 판정·복구를 끝낸 **뒤**(정상 분기의 `exit 0` 직전 + 복구 분기 끝)에 `ensure` 를 두고, 호출에 `timeout`(예 60초) 또는 백그라운드 실행을 적용. 락(`.deploy.lock.d`)은 `ensure` 가 별도 `bash` 프로세스에서 잡고 끝나면 풀리므로 워치독 자체 락과는 겹치지 않는다 [확실 — 스크립트 구조상].
    - [MEDIUM-4] **운영 변경 2 제안 diff 의 셸 확장** — 기존 배포 스크립트가 `ssh … bash -s <<REMOTE`(따옴표 없는 here-doc)이면 제안문의 `$DIR`·`$(git -C "$DIR" rev-parse HEAD)`·`${OCR_FAILED:-0}` 가 **Ubuntu 쪽에서 먼저 확장**돼 비어 버린다. 기존 줄이 쓰는 방식(`\$DIR` 이스케이프 또는 따옴표 here-doc)에 맞춰야 한다 [가능성 높음 — 기존 스크립트를 이번에 다시 열람하지 않음, 이력서 14:3x 실측 기록 기준]. 또 `exit "${OCR_FAILED:-0}"` 가 `:8000` 롤백 경로·webhook 성공 판정에 미치는 영향은 적용 전 기존 스크립트 끝부분(`trap`·`exit` 규칙)으로 확인 필요 — 적용 전 사용자에게 diff 를 다시 보여 줄 것.
    - [MEDIUM-5] `app/ocr_server.py`(uvicorn 설정) — 연결 후 **아무것도 보내지 않는 TCP 연결에는 시간 제한이 없다**(직접 확인: 12초 뒤에도 서버가 닫지 않음, `limit_concurrency` 는 요청 단위라 이런 연결을 세지 않음). 허용 출발 주소 검사는 요청 처리 단계라 TLS 연결 자체는 아무 호스트나 열 수 있어, 같은 LAN 의 기기 하나가 파일 서술자(macOS 비로그인 셸 기본 한도 256 [추측])를 소진하면 OCR 포트가 멈춘다(`:8000` 은 별개 프로세스). 수정 제안: `ocr-service.sh` 에서 `ulimit -n` 상향 + (p0-5 단계 2 의) pf 로 8300 을 Ubuntu·loopback 만 허용, 또는 앞단 연결 한도. 가용성 위험이고 데이터 노출은 없다.
    - [LOW-1] `app/routes/ocr.py:253-268` `/health/deep` 은 인증도 출발 주소 검사도 없다 — 도우미 존재·버전·sha 일치 여부와 Redis 상태를 아무 접속자에게 보이고 호출마다 Redis `ping` 을 한다. 노출 정보는 작다. 수정 제안: `require_allowed_origin` 을 붙인다(`ocr-service.sh` 의 `/health` 는 liveness 만 쓰므로 영향 없음).
    - [LOW-2] `app/ocr.py:179-185` `_is_number` — `math.isfinite(매우 큰 정수)` 는 `OverflowError` 를 내며 `run()` 의 `except (ValueError, TypeError, KeyError)` 에 안 잡혀 500 + 트레이스백(내용은 없음)이 된다. 도우미는 신뢰 대상이라 실제 가능성은 낮다. 수정 제안: `OverflowError` 추가.
    - [LOW-3] 로그 `ocr-stdout.log`·`ocr-stderr.log` 는 요청마다 1줄을 영구 누적하고 회전이 없다(허용 필드뿐이라 내용 위험은 없음). 수정 제안: 회전 또는 크기 점검.
    - [LOW-4] 인증서 교체(`ocr-tls-cert.sh --rotate`)는 서버가 한 인증서만 제시하므로 앱의 `ca` 고정값을 바꾸는 순간 짧은 단절이 생긴다(완료 기준 "교체 절차 기록" 미충족 상태). 수정 제안: 새 인증서를 먼저 생성해 앱의 `ca` 묶음(구+신)에 추가 → 서버 교체·재시작 → 구 인증서 제거 순서를 이 이력서에 적는다. 만료 약 2029-02(825일).
    - [LOW-5] `app/ocr.py run_process` — 도우미 표준 출력은 `communicate` 가 전부 메모리로 읽은 뒤에야 `MAX_HELPER_OUTPUT_BYTES` 를 검사한다. 도우미는 신뢰 대상이고 sha256 으로 고정돼 실제 위험은 낮다.
    - [LOW-6] 해시 확인과 exec 사이 교체 경쟁(Developer 가 이미 기록)은 같은 계정·0700 디렉터리 전제에서 수용 가능 — `.deploy` 와 무관.
  - **안정성 확인(문제 없음 [확실/가능성 높음])**: 슬롯은 본문 읽기 전에 잡고 모든 경로(408·413·415·도우미 오류·취소)에서 `finally` 로 반환 · `asyncio.wait_for(Semaphore.acquire)` 경합은 Python 3.14 에서 해결된 구현 · 시간 초과/취소 시 `killpg(SIGKILL)` 후 `wait`(5초 상한) · 정상 종료 뒤에는 그룹 종료 안 함(pgid 재사용 경쟁 회피, 합리적) · sha256 계산은 `asyncio.to_thread` 라 이벤트 루프를 막지 않음 · 본문 메모리는 동시 2 × 20MB 로 제한(본문 읽기 전에 슬롯) · 셸 미사용(argv, 최소 환경, cwd `/`, 표준 오류 DEVNULL) · IPv4 매핑 IPv6(`::ffff:`) 정규화 포함.
  - **Swift 도우미 확인**: 매직 바이트(Python 과 같은 규칙) → ImageIO 유형 허용 목록 → **헤더 속성만으로 긴 변/픽셀 상한(디코드 전)** → 상태 완료 검사 → Vision. TIFF 는 0번째 프레임만, HEIC 는 mif1 호환 브랜드 검사로 AVIF 제외, 자기 시한 `alarm`, 표준 오류는 고정 코드만. 이 기기에서 컴파일·실제 Vision 은 Developer 기록과 시험(`test_ocr_real_helper.py`, 3 passed)으로 확인. M4 컴파일·충돌 보고서·디스크 무기록은 미검증.
  - **기존 코드 영향**: `app/config.py` 는 `ocr_*` 추가뿐(기존 기본값 불변, git diff 확인) · `app/main.py` 수정 없음 · 전체 시험 706 passed·1 skipped(Leader 실행, 이번에는 OCR 3파일만 재실행).
  - **QA(tester)에 넘길 high_risk_areas**
    1. `scripts/ocr-service.sh:93-103` start 의 거짓 성공(MEDIUM-1) — PID 파일 삭제 후 `start`, 포트 점유 서버 있을 때 동작
    2. `ensure` 와 헬스 503(MEDIUM-2) — 동시 요청 9개 이상일 때 `ensure` 가 서버를 죽이는지, `.deploy.lock.d` 존재 시 건너뛰는지, 락 경합
    3. `app/routes/ocr.py:192-207` 슬롯 반환 — 업로드 도중 연결 끊김·408·413·415·도우미 12/10/20 종료·504 각각 직후 `slots` 가 2 로 복구되는지, 시간 초과 직후 도우미 프로세스 그룹·좀비·열린 fd 수
    4. 실제 도우미 + M4(macOS 26.3·swiftc 6.2.4): 공개 13장 178/199, 요청 중 `lsof -p <도우미 pid>` 와 `~/Library/Caches` 전후(Vision 캐시에 이미지 파생물이 남는지 — `HOME` 을 도우미에 넘기고 있음), 충돌 보고서 내용
    5. 로그·계량 캡처 단언: 오류 경로(500 `ocr_engine_error`, 도우미 비정상 출력, Redis 장애 시 500 트레이스백)에서 인식 글자·좌표가 `ocr-stderr.log` 로 새지 않는지
    6. TLS: Ubuntu 앱(Node)에서 실제 `ca` 고정 + 교체 절차, TLS 1.1 거부(클라이언트가 LibreSSL 이 아닌 도구로 재확인), 유휴 연결/느린 업로드 상황
    7. 운영 변경 2·5 diff(MEDIUM-3·4) 적용 전 재검토 — 적용 후 `:8000` 헬스·롤백 경로 회귀

- [C2 Codex 지적 판정] (Read 전용, 내용 기준 — developer 수정 중 작업 트리 확인. Codex 실행은 incomplete(snapshot_modified)라 참고용)
  1. **해소됨(오탐 취급)** — 현재 `app/ocr.py` 는 `_interact`/`_read_capped` 로 상한 초과 즉시 `_OutputTooLarge` → 그룹 SIGKILL + `_reap`, 시간 초과·취소(`BaseException`)도 같은 정리 경로. 지적한 `communicate` 구조가 이미 없어짐(L5 수정). [확실]
  2. **부분 채택(Low로 강등)** — 처리 단계(`rt.helper.run`)에는 연결 끊김 감시가 없어 도우미·슬롯이 `timeout`(기본 상한)까지 점유되는 것은 사실. 다만 상한이 있고 슬롯 2·단일 사용자라 영향은 재시도 일시 `ocr_busy` 뿐. 수정 방향: 선택 사항 — `request.is_disconnected()` 감시 태스크와 도우미 대기를 경합시켜 끊기면 취소(그룹 kill). 필수 아님. [가능성 높음]
  3. **오탐(전제 오류)** — `ensure` 는 `.deploy.lock.d` 를 만들지 않고 존재만 읽는다(`DEPLOY_LOCK_DIR` 확인 후 skip). 자신의 `OCR_LOCK` 은 PID 기록 + 죽은 PID 회수 로직이 있어 SIGKILL 잔존 락이 자동 회수된다. 잔여 극소 틈: `mkdir` 직후 `pid` 기록 전 SIGKILL 이면 pid 파일이 비어 영구 잔존 — 확률 극소, 수정하려면 빈 pid 락을 mtime 기준(예 120초)으로 회수. 선택 사항. [확실]
  4. **채택(Medium)** — `ocr-tls-cert.sh --rotate` 는 기존 cert/key 를 `mv` 한 뒤에 생성하므로 openssl 실패 시 활성 인증서 부재 + `ensure` 는 파일 없음이면 조용히 건너뜀. 수정 방향: 임시 경로에 먼저 생성·검증 → 성공 후에만 구본을 `*.STAMP` 로 옮기고 승격, 실패 시 구본 유지/복원. [확실]
  5. **채택(Medium)** — `build-ocr-helper.sh` 는 `current` 교체(ln/mv)가 `--self-test` 보다 앞이라 시험 실패해도 새 도우미를 가리킨다. 수정 방향: `--self-test` 를 링크 교체 앞으로 옮기거나 실패 시 이전 대상으로 복원. [확실]

### 재검증(수정분) — REV-013-2 (2026-11-20 17:0x, reviewer/Sonnet)

- **판정: PASS-with-Minor** — Critical 0 · High 0 · Medium 0(신규) · Low/Minor 4(신규). 코드 수정 없음(Read 전용 + 시험·임시 서버 실행). LSN-0009 범위 대조: 두 번째 수정에서 바뀐 파일 mtime 16:31~16:43 = `app/ocr.py`·`app/routes/ocr.py`·`scripts/ocr-service.sh`·`scripts/ocr-tls-cert.sh`·`scripts/build-ocr-helper.sh`·`tests/test_ocr.py`·`tests/test_ocr_server.py`·`docs/local-llm.md`·`docs/ocr-ops-patches.md` 뿐 — **범위 밖 변경 없음** [확실]. (`CLAUDE.md`·`README.md`·`ocr_main.py`·`ocr_server.py`·`config.py`·Swift 도우미는 1차 시각 그대로.) `.codex/*`·`.agents/*`·roadmap 은 감사 대상 아님.
- **직접 실행한 검증**
  - 전체 `pytest -p no:cacheprovider`: **726 passed · 1 skipped, rc 0**(58초) — Leader 결과와 일치 [확실].
  - 임시 포트 18622·scratchpad 사본(`.env` 없음, 도우미 없음)으로 `ocr-service.sh` 실제 실행(띄운 PID 는 모두 PID 로만 종료, 끝난 뒤 포트 비어 있음 확인):
    M1 — 남의 리스너(http.server)가 포트 점유 → `start` 실패(rc 1)·**상대 프로세스 생존**·PID 파일 미작성 / 서버 실행 중 PID 파일 삭제 후 `start` → "our app.ocr_server … recovering" → 옛 PID 종료·새 PID 리슨·health ok.
    M2 — 정상 `ensure` 무출력 / `kill -STOP` 으로 무응답 만든 서버: 1회 → "failure 1/2" 대기, 2회 → 재기동(강제 종료 포함 **40초**, 상한 55초 안) / 배포 잠금(`.deploy.lock.d`) 있으면 건너뜀(그 잠금을 만들지 않음).
    M3 — 방금 만든 빈 OCR 잠금 → 건너뜀, mtime 120초 초과 빈 잠금 → 회수 후 진행(C2-3).
  - `ocr-tls-cert.sh`: 최초 생성 → `--rotate` 성공(구본 `*.STAMP` 복사 보관) → 잘못된 SAN 으로 `--rotate` 실패 시 **기존 파일 4개 그대로·임시 파일 잔존 없음**(C2-4).
  - uvicorn 0.49.0 의 h11·httptools `receive()` 소스를 직접 확인: 본문 완료 뒤 `receive()` 는 `message_event` 를 기다리다 끊김·응답 완료 때만 `http.disconnect` 를 돌려준다 → `_wait_disconnect` 전제 성립 [확실]. `MeteringMiddleware`·`NoStoreMiddleware` 는 순수 ASGI 라 `receive` 를 가로채지 않는다 [확실].
- **지적별 해소 여부**
  | 지적 | 판정 | 근거 |
  |---|---|---|
  | M1 start 거짓 성공 | **해소** | 위 실행 시험. 순서(새 PID 생존 → 그 PID 리슨 → 엄격 헬스)·남의 프로세스 미종료·다른 디렉터리 `ocr_server` 거부 코드 확인 |
  | M2 ensure 503 오인 | **해소** | `alive()` 는 `-f` 없는 curl(HTTP 응답이면 종료 0), 연결/TLS/3초 시간 초과만 다운, 연속 2회 또는 프로세스 없음만 재기동. 실행 시험 |
  | M3 워치독 위치·지연 | **해소(제안 수준)** | 제안 diff 는 `:8000` 판정·복구 **뒤**에서만 `ensure` 를 `nohup … &`(`200>&-`)로 떼어 호출 → 워치독 종료 시간·종료 코드 무영향. `ensure` 는 `.deploy.lock.d` 를 보기만 하고 OCR 전용 잠금 사용, 자기 시한 55초. 워치독 재기동 분기 끝에서 `:8000` mkdir 잠금을 먼저 놓고 `trap - EXIT` 하는 순서 확인 |
  | M4 운영 변경 2·5 diff | **해소(문서 수준) + Minor 3** | 아래. 변경 5 는 `set -euo pipefail` 아래서 안전(`ocr_ensure` 는 항상 0 반환, `${HELD_LOCK_DIR:-0}`, `rc` 로 기존 종료 코드 보존). 변경 2 는 따옴표 here-doc 전제와 OCR 실패 시 `:8000` 롤백 비호출(성공 표지 뒤·else 밖)이 맞다 |
  | M5 무요청 TCP 연결 | **미수정(1차 지시대로)** — 열린 Medium 으로 QA/Leader 에 이월. 가용성만, 데이터 노출 없음 |
  | L1 `/health/deep` 출발 주소 | **해소** | `dependencies=[Depends(require_allowed_origin)]`, Redis ping 전 403, 시험 추가 |
  | L2 OverflowError/NaN | **해소** | `_is_number` 의 OverflowError 처리, `parse_constant` 로 NaN/Infinity 토큰 거부, 예외 묶음에 `OverflowError`·`RecursionError` 추가 → 500 `ocr_engine_error` |
  | L5 출력 상한 읽기 | **해소** | `_read_capped` 가 64KB 단위로 읽다 8MB 초과 즉시 `_OutputTooLarge` → 그룹 SIGKILL·회수. **표준 오류 DEVNULL 유지 판단 동의** — 파이프가 없어 읽는 양 0·교착 불가, 계약상 로그에 도우미 stderr 를 남기지 않으므로 지시(4KB 읽고 버림)보다 강한 형태 [확실] |
  | L3·L4·L6 | 미수정(지시대로) | L4(인증서 교체 중 앱 고정값 단절)는 문서에 "restart → 같은 시점에 앱 고정 인증서 교체"로만 적혀 있어 구+신 병행 절차는 아직 없음(Low) |
  | C2 지적 1 (communicate 상한) | 오탐/해소 | 구조가 이미 `_interact` 로 바뀜 |
  | C2 지적 2 끊김 감시 | **해소** | `_run_watching_disconnect` — 도우미 태스크와 `receive()` 경합, 끊기면 취소 → `run_process` 의 `BaseException` 경로가 그룹 SIGKILL·회수, `finally` 에서 슬롯 반환. 시험(자식 소멸·슬롯 복구·499 로그) 통과 |
  | C2 지적 3 빈 pid 잠금 | **해소** | 위 실행 시험 |
  | C2 지적 4 인증서 교체 | **해소** | 위 실행 시험(임시 생성→쌍 일치·SAN·만료 검증→복사 보관→rename, 두 번째 rename 실패 시 키 복원) |
  | C2 지적 5 빌드 자체 시험 | **해소** | `--version`·`--self-test` 를 `ln -sfn … && mv -f` 앞에서 항상 실행, 실패 시 `die`(링크 유지). 가짜 swiftc 시험 2건 통과 |
- **새 지적(모두 Minor/Low — 적용 전 문서 보완 권고, 코드 재순환 불필요)**
  1. [MINOR-A] `docs/ocr-ops-patches.md` 변경 2: OCR 실패 시 `exit 1` 이 **`>>> OK` 뒤 남은 원격 명령**(마지막 성공 sha 기록·정리 등)과 `trap … EXIT` 의 내용(비정상 종료 때 롤백/알림을 하는 trap 이 아닌지)을 건너뛴다. 대조 ④는 잠금 해제만 본다. 권고: 대조 ⑥ "OK 줄 뒤에 다른 명령이 있는지, trap 이 종료 코드로 롤백을 분기하지 않는지" 추가, 있으면 `exit 1` 대신 플래그를 두고 스크립트 끝에서 종료.
  2. [MINOR-B] 같은 diff: `OCR_SHA="$(git -C … rev-parse HEAD)"` 가 `[ -f … ocr-service.sh ]` 검사 **앞**이라 `set -e` 원격에서 git 실패 시 OCR 과 무관하게 종료한다 → 검사 안으로 옮기거나 `|| echo unknown`. 또 `bash build-… && bash ocr-service.sh restart` 두 호출에 `</dev/null` 을 붙이면 `bash -s` 의 here-doc 스트림을 자식이 읽을 여지가 아예 없어진다(지금 코드는 stdin 을 읽지 않는 것으로 확인 — 방어 차원). 배포 시간(restart 최대 약 120초 + 컴파일)이 webhook/ssh 시간 제한 안인지도 적용 때 확인.
  3. [LOW-A] `ensure` 는 새 `ocr-server.crt` 로 검증하므로 `--rotate` 직후 옛 인증서를 든 서버는 "무응답"으로 집계돼 2분 안에 자동 재기동된다(앱 고정값 교체 시점보다 빠를 수 있음). 교체 절차에 "restart 와 앱 교체를 먼저 같은 창에서" 한 줄 필요.
  4. [LOW-B] 무응답 서버 재기동 최악 소요 40초(55초 시한 대비 여유 15초) — 시한을 넘으면 124 로 끝나 새 서버가 검증 없이 남을 수 있으나 다음 분 `ensure` 가 `alive` 로 판정한다. 수용 가능.
  (참고) 변경 5 diff 의 둘째 `@@` 에는 줄 번호가 없어 수동 적용이다 — 문서가 대조 ①~④를 먼저 요구하므로 충분.
- **미검증(내가 못 한 것)**: M4(macOS 26.3·swiftc 6.2.4)에서의 실행 · 실제 Ubuntu 배포 스크립트·M4 워치독 원본 대조(문서·Leader 확인 사실 기준) · 실제 uvicorn 위에서 처리 중 끊김(소스 규칙+ASGI 직접 시험) · `limit_concurrency` 503 의 실서버 유발 · `limit_concurrency` 포화 중 `alive` 동작(HTTP 응답이면 생존이라는 논리만) · Swift 도우미(이번 수정 범위 밖).
- **QA(tester)에 넘길 high_risk_areas (갱신)**
  1. `ocr-service.sh` 실서버(M4): PID 파일 삭제 후 `start`, 남의 프로세스 점유, `kill -STOP` 무응답 2회 재기동(≈40초), 배포 잠금·OCR 잠금 겹침(배포 `restart` 가 ensure 를 70초 기다림) — 위 임시 포트 시나리오를 M4 실경로로 재실행
  2. 운영 변경 2: 적용 전 대조 ①~⑤ + **MINOR-A 의 ⑥**, 적용 후 `:8000` 헬스·롤백 경로 회귀, OCR 일부러 실패시켜 `:8000` 유지·잠금 해제·webhook 판정 확인
  3. 운영 변경 5: 적용 후 워치독 종료 시간·종료 코드 불변, `ocr-ensure.log` 증가량(정상 시 0), `:8000` 중단 상황에서 복구 지연 없음
  4. 처리 중 연결 끊김 실서버(uvicorn+TLS): 도우미 소멸·`slots` 2 복구·499 로그 / 느린 업로드 408 / 슬롯 포화 503
  5. 도우미 출력 폭주·표준 오류 대량(5MB) 교착 없음·로그에 글자 미유출 / 공개 13장 178/199 재평가 / 요청 중 `lsof` 로 디스크 무기록
  6. TLS: Node 고정 `ca` 로 `--rotate` 전환 시 단절 길이, M5(무요청 TCP) 열린 상태 확인

## QA 기록

### [2026-11-20 17:08 KST] 배포 직전 전체 QA (tester/Haiku, M2 개발 맥) — 판정: FAIL 아님 · 실서버 인증 경로 NOT_VERIFIED
- 범위: 작업 트리(미커밋), REV-013-2 high_risk_areas 1~6 중 M2에서 가능한 것. M4 실측은 범위 밖.
- 실행 명령:
  - `~/.node-local/m4api-venv/bin/python -m pytest -p no:cacheprovider -W ignore -q` → **726 passed · 1 skipped** (Leader 기준 일치, 1 skipped 는 OCR 밖 파일)
  - `pytest -rs tests/test_ocr.py tests/test_ocr_server.py tests/test_ocr_real_helper.py` → 전부 통과, 생략 0
  - `OCR_HELPER_DIR=<scratch>/helper bash scripts/build-ocr-helper.sh` → 컴파일·self-test pass, sha256 `fbb74c18…` 파일 내용과 `.sha256` 일치
  - `OCR_TLS_DIR=<scratch>/tls bash scripts/ocr-tls-cert.sh` → 임시 자체 서명 인증서 생성
  - `HOME_M4_API_DIR`·`OCR_PORT=18631`·`OCR_PYTHON` 등 환경 변수로 `bash scripts/ocr-service.sh start` (scratch 사본 `app/`)
- 항목별 판정:
  | 항목 | 판정 | 근거 |
  |---|---|---|
  | 전체 pytest | PASS | 726 passed · 1 skipped |
  | 도우미 빌드·자체 시험 | PASS | build 스크립트 self-test pass, version 1.0.0 |
  | 고정 인증서 TLS 1.2 | PASS | `curl --tls-max 1.2 --cacert` → 200 |
  | 고정 인증서 TLS 1.3 | PASS | `curl` 기본(SecureTransport 협상) → 200 · `openssl s_client -tls1_3 -CAfile … -verify_ip 127.0.0.1` → verify 0 ok |
  | TLS 1.1 / 1.0 거부 | PASS | 완화 설정 OpenSSL 클라이언트(`MaxProtocol=TLSv1.1`)로 핸드셰이크 → `unexpected eof` (서버 거부) |
  | 다른 인증서·시스템 CA | PASS | 시스템 CA `--cacert` 없이 → curl 60 · 다른 자체 서명 인증서 고정 → 60 |
  | 평문 HTTP | PASS | `http://127.0.0.1:18631/health` → 응답 없음(curl 52) |
  | 위조 `X-Forwarded-For`·`X-Real-IP`·`Forwarded` | PASS | 허용 목록 10.9.9.9 만 있는 별도 인스턴스(:18632), 루프백 요청에 위조 헤더 → 전부 403. 헤더 무시 확인 |
  | Cache-Control | PASS | `/health` 200 · POST 무키 401 모두 `cache-control: no-store` |
  | 무키·빈 키 | PASS | 401 (Redis 호출 전) |
  | 키 존재·Redis 없음 | PASS(fail-closed) | 임의 키 → 500 Internal Server Error, 처리 안 됨 (Minor: 본문이 평문 500, JSON 오류 봉투 아님) |
  | GET /v1/ocr/image | PASS | 405 |
  | 알 수 없는 경로 | PASS | 404 |
  | :8000 앱의 `/v1/ocr/image` | PASS | `app.main` TestClient → POST·GET 모두 404 |
  | 도우미 직접 실행(합성 이미지) | PASS | 글자 있는 PNG 800×200 → `QAHELLO 2026` 1줄 conf 1.0 · 빈 PNG → lines [] · GIF/빈 입력 → rc 11 `unsupported_format` · 진짜 픽셀 폭탄 8000×8000 PNG → rc 12 `dimensions_exceeded` · 도우미 실행 전후 scratch 파일 집합 변화 없음 |
  | `ocr-service.sh` start (포트 점유) | PASS | 남의 `http.server` 가 18633 점유 → "refusing to start", 상대 프로세스 생존, PID 파일 미작성 |
  | `ocr-service.sh` start (PID 파일 삭제 후) | PASS | 우리 `app.ocr_server` 확인(cwd = scratch) 후 복구 → 옛 PID 종료·새 PID 리슨·health 200 |
  | `ocr-service.sh` start (PID 파일 살아 있음) | PASS | "already running" rc 0 |
  | check / stop | PASS | check 정상 0 · stop 은 PID 로만 종료, 종료 뒤 포트 0 |
  | ensure (정상·정지 후) | PASS | 정상 rc 0 무출력 · 정지 상태 → "restarting" 후 재기동, health 200 |
  | 로그 글자 누출 | PASS | 서버 stdout/stderr·도우미 실행 로그에 `QAHELLO`·`HELLO 2026` 문자열 없음 (※ 실서버 이미지 요청 로그가 없어 약한 증거) |
  | 종료 후 포트·프로세스 | PASS | 18631·18632·18633 리슨 0, 띄운 PID 는 모두 PID 로만 종료 |
  | 요청 중 `lsof` 디스크 무기록 | NOT_VERIFIED | 실서버 POST 는 키 인증에 Redis 필요 → 처리 경로 미도달. 코드상 도우미 입력은 stdin 파이프(`_feed_stdin`), 임시 파일 생성 코드 없음(grep 확인) — 실행 증거 아님 |
  | 처리 후 디스크 전후 비교(요청 경로) | NOT_VERIFIED | 위와 같은 이유 |
  | 실서버 200/415/422 · 슬롯 복구 · 연결 끊김 499 · 408 · 503 포화 | NOT_VERIFIED(실서버) | Redis 부재. 대신 pytest 의 ASGI 기반 시험(`test_saturated_slots_return_503_busy`, `test_slow_upload_is_408_and_releases_slot`, `test_client_disconnect_during_processing_kills_helper_and_frees_slot`, `test_real_vision_reads_synthetic_image` 등)이 통과 — 실서버·실 TLS 소켓 경로는 미검증 |
  | 공개 13장 178/199 · 디스크 기록 M4 실측 · `~/home-m4-api-run`·`.env`·홈 키 자료 점검 | NOT_VERIFIED(M4 실측 단계) | 이 기기 범위 아님 |
  | 처리 중 연결 끊김 실서버 (uvicorn+TLS) | NOT_VERIFIED | 위와 동일 |
  | 운영 변경 2·5 적용 후 워치독·webhook 판정 | NOT_VERIFIED | 운영 장비 미접속, 범위 밖 |
- 결함: 신규 Critical·High·Medium 없음. Minor 1건 — 키 저장소(Redis) 장애 시 `POST /v1/ocr/image` 가 JSON 오류 봉투 없이 평문 500 을 반환(처리는 되지 않음, fail-closed). 재현: Redis 미기동 상태에서 임의 `X-API-Key` + 유효 PNG 를 `https://127.0.0.1:18631/v1/ocr/image` 로 POST → 500. 기대: 503 `{"error": …}` 같은 고정 봉투 권고(사용자 영향 낮음).
- 정리: 띄운 서버·서브 인스턴스 PID 로만 종료, 포트 18631·18632·18633 비어 있음 확인. scratch 이미지·인증서·실행 사본·로그 삭제 완료. 소스·저장소 미수정, 커밋·push 없음.
- 결론: 판정 **PASS (실서버 인증 경로·M4 실측 NOT_VERIFIED)**. 배포는 M4 실측과 webhook 체크 뒤 사용자 승인이 필요하다 — 이 기록은 배포 승인이 아니다.

## Codex 검토

### [2026-11-20 15:48] C1 adversarial-review focus=security — done
- judge 판정: `## 판단 기록`의 intake(2026-11-20 15:2x, R2·opus·demo=none) — codex_required=true / 호출 차수: 1/4
- 대상: repo=home-m4-api base=30af6d7(task_file) snapshot=bd0a6de
- 지적 3건:
  - [high] 이력서 설계 절(본문 업로드 단계) — 업로드 시간·동시 입장 수·메모리 상한이 없고 세마포어가 본문 전체 누적 뒤에만 잡혀, 느린 대용량 업로드로 연결·메모리를 장시간 점유할 수 있음 → 입장 수·메모리 예산 제한, 본문 수신 절대 시간 제한, 대기 요청 수 제한 (권고 기록)
  - [medium] 설계 파일 배치·출발 주소 절 — Uvicorn 기본 `proxy_headers` 와 상속된 `FORWARDED_ALLOW_IPS` 가 `*` 이면 위조 `X-Forwarded-For` 로 `request.client` 가 바뀔 수 있음 → 직접 TLS 서버에서 `proxy_headers=False` 명시, 환경값 검증 (권고 기록)
  - [medium] 요청당 로그 절 — Uvicorn 기본 접근 로그가 쿼리 문자열을 포함한 경로를 기록할 수 있음 → `access_log=False` 또는 경로 비기록 로그로 교체 (권고 기록)
- 검토하지 못한 범위: 인계에서 제외한 역할·스킬·roadmap·지정 절 밖 본문 / 운영 환경변수·Uvicorn 실제 버전 미확인(운영 M4 미접속) / 구현·TLS 연결·인증서 교체·압축 폭탄·도우미 교체 경쟁·프로세스 종료·배포 락의 실행 검증 미수행
- 원본: /Volumes/homes/brownjeon/project/.claude/state/codex-review/runs/20261120T064234Z-task-013-C1/raw.txt
- 채택·기각 판정은 Reviewer 몫(이 기록은 지적을 요약만 함). 파일 변경 없음(files_modified_in_snapshot = []).

### [2026-11-20 16:27] C2 adversarial-review focus=error_handling — 실패(snapshot_modified, 지적은 참고용)
- judge 판정: `## 판단 기록`의 C2 codex_gate(2026-11-20 16:2x) — codex_required=true / 호출 차수: 2/4
- 대상: repo=home-m4-api(범위 한정 격리 저장소) base=339744194e55(범위 한정 base, 원본 base_ref 30af6d7 의 app/config.py) snapshot=55e4ae7f3559
- 범위 한정 방법(표준 절차와 다름): 래퍼는 작업 트리 전체를 스냅샷으로 떠서 범위 밖 파일(.codex·.agents·README·CLAUDE.md·docs·Vault 로그)이 Codex 입력에 들어간다. 이를 피하려고 인계 허용 파일 12개만 담은 임시 저장소(scratchpad `c2-scope-repo`)를 만들어 `--repo`·`--base` 로 실행했다. 범위 밖 파일은 Codex 에 전달되지 않았다. app/config.py 는 파일 전체가 들어갔고 diff 는 ocr_* 32줄뿐이다.
- 실행 상태: wrapper `status=incomplete`, `reason=snapshot_modified`(exit 0, 419초, 파싱 성공). 격리 스냅샷의 config.py 는 실행 뒤 작업 트리와 달라졌다고 감지됐다. 원인 미확인(read-only 샌드박스 설정, 래퍼의 스냅샷 로직 점검 필요). 실행 뒤 원본 스냅샷 blob 과 작업 파일은 일치함을 확인했다.
- 지적 5건(참고용, Reviewer 채택·기각 판단 전):
  - [medium] app/ocr.py:141 — 파이프 읽기가 버퍼 상한으로 멈춘 순간 communicate 가 시간 초과·취소되면 파이프·출력 메모리 정리가 늦어질 수 있음 (권고: communicate 를 shield 로 보호, 회수 실패 시 파이프 명시적 닫기)
  - [medium] app/routes/ocr.py:202 — 본문 수신 뒤 처리 중 클라이언트가 끊기면 도우미·슬롯이 끝까지 유지되어 재시도 요청이 ocr_busy 로 밀릴 수 있음 (권고: 연결 종료 감시와 도우미 대기를 함께 두고 끊기면 취소)
  - [medium] scripts/ocr-service.sh:152 — ensure 가 .deploy.lock.d 를 만든 뒤 SIGKILL 로 죽으면 트랩이 실행되지 않아 락이 남고 워치독 복구가 계속 생략됨 (권고: 락에 소유 PID·시작 시각 기록, 소유자가 없는 락만 회수)
  - [medium] scripts/ocr-tls-cert.sh:54 — --rotate 에서 기존 파일을 옮긴 뒤 새 생성·승격이 실패하면 활성 인증서·키가 없는 상태로 남고 ensure 가 파일 누락을 건너뜀 (권고: 임시 경로에서 먼저 생성·검증, 실패 시 복원)
  - [medium] scripts/build-ocr-helper.sh:74 — --self-test 가 실패해도 current 링크가 새 도우미를 가리킴 (권고: 시험 통과 뒤에만 current 교체)
- 검토하지 못한 범위(Codex 보고): TCP/TLS 실연결·서버 종료·fd 누수 재현 없음(소스·메모리 대역만) · M4/M2 Swift 빌드·Apple Vision 실행·충돌 보고서 · auth·errors·metering·store 구현(인계 밖) · 실제 Redis 장애 시 동작 · 운영 배포·워치독 원본·제안 diff 적용 뒤 롤백 · 계약서 원문 §4~§8
- Reviewer 가 이미 낸 Medium 5건(start 거짓 성공·ensure 503·워치독 지연·here-doc·무요청 TCP)은 인계에 알렸고 Codex 출력에는 다시 나오지 않았다.
- 원본: /Volumes/homes/brownjeon/project/.claude/state/codex-review/runs/20261120T072643Z-task-013-C2/raw.txt
- 상태 기록: C2 Codex 검토 `실패(snapshot_modified)`. 지적 5건은 참고용이며 "검토 완료"로 쓰지 않는다. 다시 실행할지는 사용자·Leader 가 정한다. 호출 2/4 사용.

## 최종 요약

### [task-013] TheSecondBrain 용 이미지 OCR 엔드포인트 (M4 Apple Vision, TLS 8300)

- **상태**: 완료(2026-11-20 21:3x). 완료 기준 전부 충족 — nginx `/v1/ocr/` 차단은 사용자가 21:28 실행(백업 `api.미라클펭귄.com.conf.bak-task013-20261120212846`), 외부 `POST /v1/ocr/image` 0.07초 404 확인.
- **무엇이 바뀌었나**: TheSecondBrain 서버가 `https://192.168.219.100:8300/v1/ocr/image` 로 이미지 1장을 보내면 줄별 글자·신뢰도·위치(왼쪽 위 원점)와 엔진 지문을 받는다. 기존 `:8000` 게이트웨이에는 OCR 경로가 없다(404). 계약 v1 대비 추가: 408 `ocr_upload_timeout`, 403 `ocr_forbidden_origin`, `X-Request-Id` 필수, `/health/deep` 은 OCR 진입점(:8300)에 있음.
- **배포**: `c90bc3e`(코드, 20:34 KST, `>>> OK … port=8000`) → `674f888`(기록, 21:15 KST, `>>> OK … port=8000` + `>>> OCR OK … port=8300`). 같은 배포에 실린 다른 작업 없음. 이후 기록 커밋은 로컬에만(기록만 바뀐 커밋은 따로 push 안 함). 운영 변경: M4 OCR 인증서(만료 2029-02-22)·Ubuntu 배포 스크립트 OCR 단계·M4 워치독 OCR 감시·OCR 전용 키(Ubuntu `~/.config/thesecondbrain/ocr-api-key`, 0600)·OCR 서버 첫 기동. 되돌리기 `docs/ocr-ops-patches.md`.
- **AI 가 검증한 것**: 시험 726 통과·1 생략 · Reviewer PASS-with-Minor 2회 · Tester PASS · 실제 경로(Ubuntu→M4) 공개 13장 178/199·CER 3.39%(P0-3 기준과 장별 동일), 서버 처리 208~411ms · 고정 인증서만 검증 성공, 평문·시스템 CA·TLS1.1 실패 · no-store · 요청 중 디스크에 이미지·결과 파일 0(Metal 셰이더 캐시 색인 갱신만 관찰) · 충돌 보고서에 글자·이미지 흔적 0 · 로그에 글자 0 · 키 서버 자격 파일 부재 · 워치독 34초 자동 복구 · 배포 스크립트 OCR 단계 실동작.
- **AI 가 못 한 것**: `/v1/chat` 1건·소비 프로젝트 동작 확인(키 필요, `:8000` 코드 변경 없음) · Codex C2 는 래퍼 snapshot_modified 로 incomplete(지적 5건은 Reviewer 가 판정·반영, 재실행 안 함).
- **👉 사용자가 확인할 것**: 없음.
- **👉 사용자가 결정할 것**: 후속 — M4 pf 허용 목록(같은 망 기기의 OCR 약 2분 응답 불능 위험) · nginx `api.` 프록시 대상 옛 IP(.163) 정정 여부(외부 게이트웨이 경로가 지금 끊겨 있음, task-013 과 별개) · 무중단 인증서 교체(`--stage`).
- **남은 일**: 없음(후속 권고는 위 "결정할 것"). nginx 규칙은 소문자 `/v1/ocr/` 만 막는다 — 대문자 `/v1/OCR/` 은 백엔드로 넘어가지만 `:8000` 에 OCR 경로가 없어 404(대소문자 구분)라 1차 방어는 유지.
- **이슈·위험**: 무요청 TCP 연결 시간 제한 없음(수용) · Redis 장애 시 평문 500(기존 공통 동작) · 인증서 교체 때 짧은 OCR 중단 · OCR 키로 `:8000` 다른 기능 호출 가능(계약 §3-3, KB 컬렉션은 막음).
